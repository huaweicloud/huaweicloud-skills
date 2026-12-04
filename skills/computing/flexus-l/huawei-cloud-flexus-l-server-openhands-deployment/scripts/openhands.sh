#!/bin/bash
# =============================================================================
# OpenHands Docker Compose 生产级部署脚本
# 功能：通过 Docker Compose 一键部署 OpenHands，支持动态资源分配
# 资源分配模式（通过环境变量 OPENHANDS_RESOURCE_MODE 控制）:
#   - shared（默认）: 共驻部署，OpenHands 占宿主机 60% 资源
#       - OpenHands 常驻服务：占宿主机资源的 20%
#       - OpenHands Sandbox：占宿主机资源的 40%
#       剩余 40% 资源保留给宿主机系统及其他共驻服务
#   - dedicated      : 专属部署，OpenHands 占宿主机 90% 资源
#       - OpenHands 常驻服务：占宿主机资源的 30%
#       - OpenHands Sandbox：占宿主机资源的 60%
#       剩余 10% 资源保留给宿主机系统
#
# 使用方法:
#   ./openhands.sh deploy        # 一键部署（默认 shared 模式）
#   OPENHANDS_RESOURCE_MODE=dedicated ./openhands.sh deploy  # 专属部署（90%）
#   ./openhands.sh stop          # 停止服务
#   ./openhands.sh start         # 启动服务
#   ./openhands.sh restart       # 重启服务
#   ./openhands.sh status        # 查看状态
#   ./openhands.sh logs [-f]     # 查看日志
#   ./openhands.sh reconfigure   # 重新配置资源
#   ./openhands.sh validate      # 验证配置
# =============================================================================

set -euo pipefail

# ---- 颜色输出 ----
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
NC='\033[0m'

log_info()    { echo -e "${BLUE}[INFO]${NC} $*"; }
log_success() { echo -e "${GREEN}[OK]${NC} $*"; }
log_warn()    { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error()   { echo -e "${RED}[ERROR]${NC} $*"; }
log_step()    { echo -e "\n${CYAN}━━━ $* ━━━${NC}"; }

# ---- 脚本根目录与部署目录 ----
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEPLOY_DIR="${SCRIPT_DIR}/.."
OPENHANDS_DIR="${DEPLOY_DIR}/openhands-deploy"

# =============================================================================
# 0. 工具函数：浮点数运算（不依赖 bc）
# =============================================================================
float_calc() {
    # 使用 awk 进行浮点运算
    awk "BEGIN { printf \"%.2f\", $* }"
}

# =============================================================================
# 1. 工具函数：比较版本号
# =============================================================================
version_gte() {
    # 版本号比较：判断 $1 >= $2
    # 返回 0 (true) 如果 $1 >= $2, 返回 1 (false) 否则
    # 优先使用 GNU sort -V，不可用时用 awk 降级比较
    if printf '%s\n%s\n' "$2" "$1" | sort -V -C 2>/dev/null; then
        return 0
    else
        # 降级：用 awk 做简单的点分版本号比较
        awk -v a="$1" -v b="$2" 'BEGIN {
            na = split(a, pa, "."); nb = split(b, pb, ".");
            m = (na > nb) ? na : nb;
            for (i = 1; i <= m; i++) {
                va = (i <= na) ? pa[i] + 0 : 0;
                vb = (i <= nb) ? pb[i] + 0 : 0;
                if (va > vb) exit 0;
                if (va < vb) exit 1;
            }
            exit 0;
        }'
        return $?
    fi
}

# =============================================================================
# 2. Docker 自动安装与升级
# =============================================================================
ensure_docker_installed() {
    log_step "检查/安装 Docker"

    # 检查操作系统
    if [[ "$(uname)" != "Linux" ]]; then
        log_error "此脚本仅支持 Linux 系统。当前系统: $(uname)"
        exit 1
    fi

    # 检查是否为 root 或有 sudo 权限
    local has_sudo=true
    if [[ "$(id -u)" -ne 0 ]]; then
        if ! sudo -n true 2>/dev/null; then
            log_warn "当前用户非 root 且无 sudo 权限，Docker 安装/升级可能需要手动操作"
            has_sudo=false
        fi
    fi

    # ---- Docker 已安装？检查版本 ----
    if command -v docker &> /dev/null; then
        local docker_version
        docker_version=$(docker --version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' | head -1 || echo "0.0.0")
        log_info "已检测到 Docker 版本: ${docker_version}"

        # 版本检查：最低要求 20.10.0
        local min_version="20.10.0"
        if version_gte "${docker_version}" "${min_version}"; then
            log_success "Docker 版本满足要求 (${docker_version} >= ${min_version})"
        else
            log_warn "Docker 版本过低 (${docker_version} < ${min_version})，正在升级..."
            if [[ "${has_sudo}" == "true" ]]; then
                upgrade_docker "${docker_version}"
            else
                log_error "无 sudo 权限，无法自动升级 Docker。请手动升级或使用 root 权限运行"
                exit 1
            fi
        fi
    else
        log_warn "未检测到 Docker，开始自动安装..."
        if [[ "${has_sudo}" == "true" ]]; then
            install_docker
        else
            log_error "无 sudo 权限，无法自动安装 Docker。请使用 root 权限运行此脚本"
            exit 1
        fi
    fi

    # ---- 确保 Docker 服务运行 ----
    if ! docker info &> /dev/null 2>&1; then
        log_warn "Docker 服务未运行，正在启动..."
        if [[ "${has_sudo}" == "true" ]]; then
            sudo systemctl start docker 2>/dev/null || sudo service docker start 2>/dev/null || {
                log_warn "无法通过 systemctl/service 启动 Docker，尝试 dockerd..."
                nohup sudo dockerd &>/dev/null &
                sleep 3
            }
        else
            log_error "无 sudo 权限，无法启动 Docker 服务"
            exit 1
        fi
    fi

    # 最终验证
    if ! docker info &> /dev/null 2>&1; then
        log_error "Docker 服务仍未就绪，请手动启动: sudo systemctl start docker"
        exit 1
    fi
    log_success "Docker 服务运行正常"

    # ---- 检查/安装 Docker Compose ----
    ensure_compose_installed

    # ---- 配置国内镜像源 ----
    configure_docker_mirrors

    # 检查 curl（用于健康检查）
    if ! command -v curl &> /dev/null; then
        log_warn "未检测到 curl，服务就绪检测可能不可用"
        if command -v apt-get &> /dev/null && [[ "${has_sudo}" == "true" ]]; then
            log_info "正在安装 curl..."
            sudo apt-get update -qq && sudo apt-get install -y -qq curl || true
        fi
    fi

    log_success "Docker 环境就绪"
}

# =============================================================================
# 3. Docker 安装（支持主流 Linux 发行版，国内镜像源加速）
# =============================================================================
install_docker() {
    log_info "正在安装 Docker Engine..."

    # 检测发行版
    local os_id=""
    local os_codename=""
    if [[ -f /etc/os-release ]]; then
        os_id=$(grep -oP '(?<=^ID=).+' /etc/os-release | tr -d '"' 2>/dev/null || echo "")
        # 获取发行版代号（如 jammy/bookworm），apt 源需要代号而非版本号
        os_codename=$(grep -oP '(?<=^VERSION_CODENAME=).+' /etc/os-release | tr -d '"' 2>/dev/null || echo "")
        # 如果没有 VERSION_CODENAME，尝试用 lsb_release 获取
        if [[ -z "${os_codename}" ]] && command -v lsb_release &> /dev/null; then
            os_codename=$(lsb_release -cs 2>/dev/null || echo "")
        fi
    fi
    local os_arch
    os_arch=$(uname -m)
    # 将内核架构名转换为 Debian apt 架构名
    local apt_arch="${os_arch}"
    case "${os_arch}" in
        x86_64)  apt_arch="amd64" ;;
        aarch64) apt_arch="arm64" ;;
        armv7l)  apt_arch="armhf" ;;
    esac

    case "${os_id}" in
        ubuntu|debian)
            # 如果无法获取代号，回退到官方脚本
            if [[ -z "${os_codename}" ]]; then
                log_warn "无法获取发行版代号，尝试通过版本号映射..."
                local os_version_id=""
                if [[ -f /etc/os-release ]]; then
                    os_version_id=$(. /etc/os-release 2>/dev/null && echo "${VERSION_ID:-}")
                fi
                declare -A CODENAME_MAP=(
                    ["20.04"]="focal" ["22.04"]="jammy" ["24.04"]="noble"
                    ["11"]="bullseye" ["12"]="bookworm"
                )
                os_codename="${CODENAME_MAP[${os_version_id}]:-}"
                if [[ -z "${os_codename}" ]]; then
                    log_error "无法确定发行版代号 (version_id=${os_version_id})，请手动安装 Docker 后重试"
                    return 1
                fi
                log_info "映射成功: ${os_version_id} -> ${os_codename}"
            fi
            log_info "检测到 Debian/Ubuntu 系发行版 (${os_id} ${os_codename})，使用阿里云镜像源安装..."
            # 使用阿里云镜像源安装 Docker（避免 download.docker.com 国内超时）
            sudo apt-get update -qq
            sudo apt-get install -y -qq ca-certificates curl gnupg
            # 添加阿里云 Docker GPG 密钥（区分 ubuntu/debian 路径）
            sudo install -m 0755 -d /etc/apt/keyrings
            if ! sudo curl -fsSL "https://mirrors.aliyun.com/docker-ce/linux/${os_id}/gpg" | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg 2>/dev/null; then
                # 回退到官方源
                sudo curl -fsSL "https://download.docker.com/linux/${os_id}/gpg" | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
            fi
            sudo chmod a+r /etc/apt/keyrings/docker.gpg
            # 添加阿里云 Docker apt 源（区分 ubuntu/debian 路径，使用发行版代号和正确的架构名）
            echo "deb [arch=${apt_arch} signed-by=/etc/apt/keyrings/docker.gpg] https://mirrors.aliyun.com/docker-ce/linux/${os_id} ${os_codename} stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
            sudo apt-get update -qq
            sudo apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
            ;;
        centos|rhel|almalinux|rocky|fedora|amzn)
            log_info "检测到 RHEL 系发行版，使用阿里云镜像源安装..."
            # 使用阿里云镜像源（避免 download.docker.com 国内超时）
            if command -v dnf &> /dev/null; then
                sudo dnf install -y dnf-plugins-core
                sudo dnf config-manager --add-repo https://mirrors.aliyun.com/docker-ce/linux/centos/docker-ce.repo
                sudo dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
            elif command -v yum &> /dev/null; then
                sudo yum install -y yum-utils
                sudo yum-config-manager --add-repo https://mirrors.aliyun.com/docker-ce/linux/centos/docker-ce.repo
                sudo yum install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
            fi
            ;;
        arch|manjaro|endeavouros)
            log_info "检测到 Arch 系发行版，使用 pacman 安装..."
            sudo pacman -S --noconfirm docker docker-compose
            ;;
        alpine)
            log_info "检测到 Alpine，使用 apk 安装..."
            sudo apk add docker docker-cli-compose
            ;;
        *)
            # Unknown distro: try apt-based installation first, fall back to official script
            if command -v apt-get &> /dev/null; then
                log_warn "未知发行版 ${os_id}，检测到 apt-get，尝试使用阿里云镜像源安装..."
                sudo apt-get update -qq
                sudo apt-get install -y -qq ca-certificates curl gnupg
                sudo install -m 0755 -d /etc/apt/keyrings
                if ! sudo curl -fsSL "https://mirrors.aliyun.com/docker-ce/linux/debian/gpg" | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg 2>/dev/null; then
                    sudo curl -fsSL "https://download.docker.com/linux/debian/gpg" | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
                fi
                sudo chmod a+r /etc/apt/keyrings/docker.gpg
                echo "deb [arch=${apt_arch} signed-by=/etc/apt/keyrings/docker.gpg] https://mirrors.aliyun.com/docker-ce/linux/debian bookworm stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
                sudo apt-get update -qq
                sudo apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
            else
                log_error "Unsupported distro ${os_id}: no apt-get detected. Please install Docker manually."
                return 1
            fi
            ;;
    esac

    # 启动 Docker 服务
    sudo systemctl enable --now docker 2>/dev/null || sudo service docker start 2>/dev/null || true

    log_success "Docker 安装完成"
}

# =============================================================================
# 4. Docker 升级（使用阿里云镜像加速）
# =============================================================================
upgrade_docker() {
    local old_version="$1"
    log_info "正在从 ${old_version} 升级 Docker 到最新版本..."

    # Use apt-based upgrade if available (avoids unverified remote script execution)
    if command -v apt-get &> /dev/null; then
        log_info "Using apt to upgrade Docker..."
        sudo apt-get update -qq
        sudo apt-get install -y --only-upgrade -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin 2>/dev/null || sudo apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    else
        log_error "apt-get not available. Please upgrade Docker manually via apt."
        return 1
    fi

    # 重启 Docker 服务
    sudo systemctl restart docker 2>/dev/null || sudo service docker restart 2>/dev/null || true

    # 验证新版本
    local new_version
    new_version=$(docker --version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' | head -1 || echo "unknown")
    log_success "Docker 已升级到 ${new_version}"
}

# =============================================================================
# 5. Docker Compose 安装检查（国内镜像源加速下载）
# =============================================================================
ensure_compose_installed() {
    log_info "检查 Docker Compose..."

    # 优先检查 Docker Compose v2 插件（推荐方式）
    if docker compose version &> /dev/null; then
        local compose_version
        compose_version=$(docker compose version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' | head -1 || echo "unknown")
        log_success "Docker Compose v2 已就绪: ${compose_version}"
        return 0
    fi

    # 尝试安装 Docker Compose v2 插件
    log_warn "未检测到 Docker Compose v2，正在安装..."

    local os_arch
    os_arch=$(uname -m)
    local compose_version="v2.30.7"  # 稳定版本

    # 国内 GitHub 代理源（按优先级排序，多源冗余）
    local github_proxies=(
        "https://docker.m.daocloud.io/github.com/docker/compose/releases/download/${compose_version}/docker-compose-linux-${os_arch}"
        "https://ghfast.top/https://github.com/docker/compose/releases/download/${compose_version}/docker-compose-linux-${os_arch}"
        "https://github.com/docker/compose/releases/download/${compose_version}/docker-compose-linux-${os_arch}"
    )

    # 根据发行版选择安装方式
    local os_id=""
    if [[ -f /etc/os-release ]]; then
        os_id=$(grep -oP '(?<=^ID=).+' /etc/os-release | tr -d '"' 2>/dev/null || echo "")
    fi

    # 统一的下载函数：尝试多个国内代理源
    download_compose_binary() {
        local target_path="$1"
        sudo mkdir -p "$(dirname "${target_path}")"
        for proxy_url in "${github_proxies[@]}"; do
            log_info "尝试下载: ${proxy_url}"
            if sudo curl -fsSL --connect-timeout 15 --max-time 120 "${proxy_url}" -o "${target_path}" 2>/dev/null; then
                sudo chmod +x "${target_path}"
                if docker compose version &> /dev/null; then
                    return 0
                fi
            fi
        done
        return 1
    }

    case "${os_id}" in
        ubuntu|debian)
            # 先尝试通过 apt 安装（阿里云源已配置，通常包含 compose 插件）
            sudo apt-get update -qq 2>/dev/null
            if sudo apt-get install -y -qq docker-compose-plugin 2>/dev/null; then
                :
            else
                # 回退：手动下载插件（国内代理源）
                local compose_path="/usr/libexec/docker/cli-plugins/docker-compose"
                if ! download_compose_binary "${compose_path}"; then
                    log_error "Docker Compose 下载失败，所有镜像源均不可用"
                    exit 1
                fi
            fi
            ;;
        centos|rhel|almalinux|rocky|fedora|amzn)
            # 先尝试通过 dnf/yum 安装
            if command -v dnf &> /dev/null; then
                sudo dnf install -y docker-compose-plugin 2>/dev/null || {
                    local compose_path="/usr/libexec/docker/cli-plugins/docker-compose"
                    if ! download_compose_binary "${compose_path}"; then
                        log_error "Docker Compose 下载失败，所有镜像源均不可用"
                        exit 1
                    fi
                }
            else
                local compose_path="/usr/libexec/docker/cli-plugins/docker-compose"
                if ! download_compose_binary "${compose_path}"; then
                    log_error "Docker Compose 下载失败，所有镜像源均不可用"
                    exit 1
                fi
            fi
            ;;
        *)
            # 通用：手动下载 Docker Compose（国内代理源优先）
            local compose_path="/usr/local/lib/docker/cli-plugins/docker-compose"
            if ! download_compose_binary "${compose_path}"; then
                log_error "Docker Compose 下载失败，所有镜像源均不可用"
                log_error "可手动下载并放置到: ${compose_path}"
                exit 1
            fi
            ;;
    esac

    # 验证安装
    if docker compose version &> /dev/null; then
        local cv
        cv=$(docker compose version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' | head -1 || echo "unknown")
        log_success "Docker Compose 安装完成: ${cv}"
    else
        # 最后检查：是否有独立 docker-compose 命令
        if command -v docker-compose &> /dev/null; then
            log_warn "Docker Compose v2 插件未安装，但检测到独立 docker-compose 命令"
            log_warn "建议升级到 Docker Compose v2 插件"
        else
            log_error "Docker Compose 安装失败，请手动安装"
            exit 1
        fi
    fi
}

# =============================================================================
# 6. 配置国内 Docker 镜像源
# =============================================================================
configure_docker_mirrors() {
    log_step "配置国内 Docker 镜像加速源"

    local daemon_json="/etc/docker/daemon.json"
    local backup_suffix=".bak.$(date +%Y%m%d%H%M%S)"

    # 国内可靠的 Docker Hub 镜像加速源（2025年7月验证可用，按优先级排序）
    # 注意：
    #   - registry-mirrors 仅对 Docker Hub (docker.io) 生效
    #   - ghcr.io 等非 Docker Hub 注册中心通过多源降级拉取（见 prepull_images）
    #   - 以下源均经过 2025-07 实测可用，部分教育镜像源已关闭未列入
    #   - 同时配置 DNS（8.8.8.8 / 114.114.114.114）解决部分域名解析失败问题
    local mirror_list='[
    "https://docker.m.daocloud.io",
    "https://docker.1ms.run",
    "https://docker.xuanyuan.me",
    "https://docker.1panel.live",
    "https://docker-0.unsee.tech",
    "https://hub.rat.dev",
    "https://dockerproxy.net"
  ]'

    # 完整的 daemon.json 配置
    # 注意：添加 DNS 配置解决 ghcr.io 等域名解析失败问题
    local proxy_config='{
    "registry-mirrors": '"${mirror_list}"',
    "dns": ["8.8.8.8", "114.114.114.114"],
    "max-concurrent-downloads": 10,
    "max-concurrent-uploads": 5,
    "log-driver": "json-file",
    "log-opts": {
      "max-size": "100m",
      "max-file": "3"
    },
    "storage-driver": "overlay2"
  }'

    local needs_update=true
    local has_our_mirrors=false

    if [[ -f "${daemon_json}" ]]; then
        # 备份现有配置
        cp "${daemon_json}" "${daemon_json}${backup_suffix}"
        log_info "已备份现有 Docker 配置到 ${daemon_json}${backup_suffix}"

        # 检查是否已配置我们的国内镜像源
        if grep -q "docker.m.daocloud.io" "${daemon_json}" 2>/dev/null && \
           grep -q "registry-mirrors" "${daemon_json}" 2>/dev/null; then
            log_info "检测到已配置国内镜像源，验证可用性..."
            has_our_mirrors=true
            needs_update=false
        fi

        # 如果有 registry-mirrors 但不是我们的配置，合并更新
        if grep -q "registry-mirrors" "${daemon_json}" 2>/dev/null && [[ "${has_our_mirrors}" == "false" ]]; then
            log_info "检测到已有其他 registry-mirrors 配置，追加国内镜像源..."
            local existing_mirrors
            existing_mirrors=$(grep -A 20 "registry-mirrors" "${daemon_json}" | head -20)
            log_warn "建议手动将国内镜像源加入 registry-mirrors 列表："
            log_warn "  https://docker.m.daocloud.io"
            log_warn "  https://docker.1ms.run"
            log_warn "  https://docker.xuanyuan.me"
            log_warn "  https://docker.1panel.live"
        fi
    else
        log_info "创建新的 Docker 配置文件..."
        sudo mkdir -p /etc/docker
    fi

    if [[ "${needs_update}" == "true" ]]; then
        # 写入新配置
        echo "${proxy_config}" | sudo tee "${daemon_json}" > /dev/null
        log_info "已写入国内 Docker 镜像加速配置到 ${daemon_json}"

        # 重启 Docker 服务使配置生效
        log_info "重启 Docker 服务以应用镜像源配置..."
        sudo systemctl daemon-reload 2>/dev/null || true
        sudo systemctl restart docker 2>/dev/null || sudo service docker restart 2>/dev/null || {
            log_warn "尝试直接重启 dockerd..."
            sudo pkill dockerd 2>/dev/null || true
            sleep 2
            sudo nohup dockerd &>/var/log/dockerd.log &
            sleep 3
        }

        # 等待 Docker 恢复
        local wait_count=0
        while [[ ${wait_count} -lt 15 ]]; do
            if docker info &> /dev/null 2>&1; then
                break
            fi
            sleep 1
            wait_count=$((wait_count + 1))
        done

        # 验证配置是否生效
        if docker info 2>/dev/null | grep -q "Registry Mirrors"; then
            log_success "Docker 镜像源配置生效"
            docker info 2>/dev/null | grep -A 10 "Registry Mirrors" || true
        else
            log_warn "Docker 镜像源可能未完全生效，请检查 ${daemon_json}"
            log_warn "可手动重启 Docker: sudo systemctl restart docker"
        fi
    fi
}

# =============================================================================
# 7. 前置检查（整合所有检查）
# =============================================================================
preflight_check() {
    log_step "执行前置检查"

    # 1. 安装/升级 Docker
    ensure_docker_installed

    # 2. 验证 Docker 版本最低要求
    local docker_version
    docker_version=$(docker --version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' | head -1 || echo "0.0.0")
    local min_version="20.10.0"
    if ! version_gte "${docker_version}" "${min_version}"; then
        log_error "Docker 版本 ${docker_version} 过低，需要 >= ${min_version}"
        log_error "Please upgrade Docker manually: sudo apt-get update && sudo apt-get install --only-upgrade docker-ce docker-ce-cli containerd.io"
        exit 1
    fi
    log_info "Docker 版本: ${docker_version} (要求 >= ${min_version})"

    # 3. 验证 Docker Compose 版本
    if docker compose version &> /dev/null; then
        local compose_version
        compose_version=$(docker compose version 2>/dev/null | grep -oP '\d+\.\d+\.\d+' | head -1 || echo "unknown")
        log_info "Docker Compose 版本: ${compose_version}"
    elif command -v docker-compose &> /dev/null; then
        log_warn "使用独立 docker-compose 命令，建议升级到 Docker Compose v2 插件"
    else
        log_error "Docker Compose 未安装，请先安装"
        exit 1
    fi

    # 4. 最终验证 Docker 服务
    if ! docker info &> /dev/null 2>&1; then
        log_error "Docker 服务未运行，请手动启动: sudo systemctl start docker"
        exit 1
    fi

    log_success "前置检查通过"
}

# =============================================================================
# 2. 宿主机资源检测
# 说明：OpenHands 资源分配由 OPENHANDS_RESOURCE_MODE 控制
#   shared（默认）: OpenHands 占 60%（常驻 20% + Sandbox 40%），系统保留 40%（共驻部署）
#   dedicated      : OpenHands 占 90%（常驻 30% + Sandbox 60%），系统保留 10%（专属部署）
# 服务拆分（按 app:sandbox = 1:2 内部比例缩放到总占比）:
#   app     (常驻服务) : 占总资源 1/3
#   sandbox (沙箱)     : 占总资源 2/3
# =============================================================================
detect_host_resources() {
    log_step "检测宿主机资源"

    # 检测 CPU 核数（逻辑核）
    local cpu_cores
    cpu_cores=$(nproc 2>/dev/null || grep -c ^processor /proc/cpuinfo 2>/dev/null || echo "1")
    log_info "CPU 逻辑核数: ${cpu_cores}"

    # 检测总内存（MB）
    local total_mem_kb
    total_mem_kb=$(grep MemTotal /proc/meminfo 2>/dev/null | awk '{print $2}' || echo "1048576")
    local total_mem_mb=$((total_mem_kb / 1024))
    local total_mem_gb
    total_mem_gb=$(float_calc "${total_mem_mb}/1024")
    log_info "总内存: ${total_mem_mb} MB (${total_mem_gb} GB)"

    # 根据部署模式确定总资源占比
    # shared  (默认): OpenHands 占 60%（app 20% + sandbox 40%），系统保留 40%
    # dedicated      : OpenHands 占 90%（app 30% + sandbox 60%），系统保留 10%
    local resource_mode="${OPENHANDS_RESOURCE_MODE:-shared}"
    local total_ratio
    if [[ "${resource_mode}" == "dedicated" ]]; then
        total_ratio=90
        log_info "资源分配模式: dedicated（专属部署，OpenHands 占 90%）"
    else
        total_ratio=60
        log_info "资源分配模式: shared（共驻部署，OpenHands 占 60%）"
    fi

    # app 与 sandbox 按 1:2 内部比例分配（app=1/3, sandbox=2/3）
    # CPU 比例用浮点（float_calc），内存比例用整数（bash $((...)) 不支持浮点）
    local app_cpu_ratio sandbox_cpu_ratio app_mem_ratio sandbox_mem_ratio
    app_cpu_ratio=$(float_calc "${total_ratio} * 1 / 3")
    sandbox_cpu_ratio=$(float_calc "${total_ratio} * 2 / 3")
    app_mem_ratio=$((total_ratio / 3))
    sandbox_mem_ratio=$((total_ratio * 2 / 3))

    # 计算各服务的 CPU 分配
    local app_cpus
    app_cpus=$(float_calc "${cpu_cores} * ${app_cpu_ratio} / 100")
    local sandbox_cpus
    sandbox_cpus=$(float_calc "${cpu_cores} * ${sandbox_cpu_ratio} / 100")

    # 计算各服务的内存分配（MB）
    local app_mem_mb=$((total_mem_mb * app_mem_ratio / 100))
    local sandbox_mem_mb=$((total_mem_mb * sandbox_mem_ratio / 100))

    # 内存安全检查：确保每个服务至少有 512MB
    if [[ ${app_mem_mb} -lt 512 ]]; then
        log_warn "计算的常驻服务内存 ${app_mem_mb}MB 过低，调整为最低 512MB"
        app_mem_mb=512
    fi
    if [[ ${sandbox_mem_mb} -lt 512 ]]; then
        log_warn "计算的 Sandbox 内存 ${sandbox_mem_mb}MB 过低，调整为最低 512MB"
        sandbox_mem_mb=512
    fi

    # 内存上限 = 分配量本身（硬上限 = 软保证，不额外加 buffer）
    # 说明：原 +20% buffer 会在 dedicated 模式导致 limit 之和达 108% > 物理内存，
    # 触发 Linux OOM Killer。取消 buffer 对齐 lobehub 风格，两模式均安全：
    #   shared    limit 之和 = 60%  ✅
    #   dedicated limit 之和 = 90%  ✅
    local app_mem_limit_mb=${app_mem_mb}
    local sandbox_mem_limit_mb=${sandbox_mem_mb}

    # 计算 CPU 预留量（50% 的限制值）
    local app_reserve_cpus
    app_reserve_cpus=$(float_calc "${app_cpus} * 50 / 100")
    local sandbox_reserve_cpus
    sandbox_reserve_cpus=$(float_calc "${sandbox_cpus} * 50 / 100")

    # 预留系统资源摘要
    local reserve_cpus
    reserve_cpus=$(float_calc "${cpu_cores} - ${app_cpus} - ${sandbox_cpus}")
    local reserve_mem_mb=$((total_mem_mb - app_mem_mb - sandbox_mem_mb))

    # 导出变量供后续使用
    export CPU_CORES=${cpu_cores}
    export TOTAL_MEM_MB=${total_mem_mb}
    export APP_CPUS=${app_cpus}
    export APP_RESERVE_CPUS=${app_reserve_cpus}
    export APP_MEM_MB=${app_mem_mb}
    export APP_MEM_LIMIT_MB=${app_mem_limit_mb}
    export SANDBOX_CPUS=${sandbox_cpus}
    export SANDBOX_RESERVE_CPUS=${sandbox_reserve_cpus}
    export SANDBOX_MEM_MB=${sandbox_mem_mb}
    export SANDBOX_MEM_LIMIT_MB=${sandbox_mem_limit_mb}

    log_info "资源分配结果："
    log_info "  OpenHands 常驻服务: CPU=${APP_CPUS}核 (预留${APP_RESERVE_CPUS}核), 内存=${APP_MEM_MB}MB (上限${APP_MEM_LIMIT_MB}MB)"
    log_info "  OpenHands Sandbox:   CPU=${SANDBOX_CPUS}核 (预留${SANDBOX_RESERVE_CPUS}核), 内存=${SANDBOX_MEM_MB}MB (上限${SANDBOX_MEM_LIMIT_MB}MB)"
    log_info "  预留系统资源:       CPU=${reserve_cpus}核, 内存=${reserve_mem_mb}MB"

    log_success "资源检测完成"
}

# =============================================================================
# 3. 生成 .env 文件
# =============================================================================
generate_env_file() {
    log_step "生成 .env 配置文件"

    local env_file="${OPENHANDS_DIR}/.env"
    local workspace_dir="${OPENHANDS_DIR}/workspace"
    local state_dir="${OPENHANDS_DIR}/.openhands"

    # 创建必要的目录
    mkdir -p "${workspace_dir}"
    mkdir -p "${state_dir}"
    # Set ownership to container UID 10001 and restrict permissions to 770
    chown 10001:10001 "${workspace_dir}" 2>/dev/null || sudo chown 10001:10001 "${workspace_dir}" 2>/dev/null || true
    chmod 770 "${workspace_dir}" 2>/dev/null || sudo chmod 770 "${workspace_dir}" 2>/dev/null || true
    chown 10001:10001 "${state_dir}" 2>/dev/null || sudo chown 10001:10001 "${state_dir}" 2>/dev/null || true
    chmod 770 "${state_dir}" 2>/dev/null || sudo chmod 770 "${state_dir}" 2>/dev/null || true

    cat > "${env_file}" << 'ENVEOF'
# =============================================================================
# OpenHands 部署配置 - 由部署脚本自动生成
# 请根据实际环境修改以下配置
# =============================================================================

# ---- OpenHands 版本 ----
# 官方镜像：ghcr.io/openhands/agent-canvas
# 注意：新版本 OpenHands 使用 agent-canvas 镜像，端口 8000
# 官方部署命令参考：
#   docker run -it --rm -p 8000:8000 \
#     -v "$HOME/.openhands:/home/openhands/.openhands" \
#     -v "$PROJECTS_PATH:/projects" \
#     ghcr.io/openhands/agent-canvas:1.35.0
OPENHANDS_VERSION=1.35.0
# 新版本不再需要单独的 runtime 镜像（sandbox 由 agent-canvas 内部管理）

# ---- 镜像源配置 ----
# DOMESTIC_MIRROR: 是否使用国内镜像代理（true=国内加速, false=官方直连）
DOMESTIC_MIRROR=true
#
# OpenHands 官方镜像：ghcr.io/openhands/agent-canvas
# 国内访问 ghcr.io 需要通过代理。脚本会自动尝试多个源拉取。
#
# 镜像源优先级（脚本自动按顺序尝试）：
#   1. ghcr.m.daocloud.io/openhands/agent-canvas  （DaoCloud 代理 ghcr.io，域名替换）
#   2. swr.cn-north-4.myhuaweicloud.com/ddn-k8s/ghcr.io/openhands/agent-canvas  （华为云 SWR）
#   3. ghcr.io/openhands/agent-canvas  （官方直连，需 DNS 配置支持）
#
# 如需手动指定镜像，取消下面注释并填写（将覆盖自动检测）
# OPENHANDS_IMAGE=ghcr.m.daocloud.io/openhands/agent-canvas:${OPENHANDS_VERSION}

# ---- 端口配置 ----
# 新版 OpenHands agent-canvas 默认端口为 8000
OPENHANDS_PORT=8000

# ---- 工作目录 ----
# 官方路径映射：$HOME/.openhands → /home/openhands/.openhands
#               $PROJECTS_PATH  → /projects
# 以下路径由脚本自动填充，请勿手动修改
OPENHANDS_STATE_DIR=__STATE_DIR__
PROJECTS_PATH=__WORKSPACE_DIR__

# ---- LLM 配置（重要：建议在 Web UI 中配置 API Key）----
# OpenHands 会在首次启动后通过 Web UI 配置 LLM
# 如需预置，可取消注释并填写
# LLM_MODEL=gpt-4o
# LLM_API_KEY=your-api-key-here
# LLM_BASE_URL=https://api.openai.com/v1

# ---- 日志配置 ----
LOG_ALL_EVENTS=true
DEBUG=false

# ---- Sandbox 资源限制（由部署脚本根据宿主机资源和 OPENHANDS_RESOURCE_MODE 自动计算）----
# shared 模式: 常驻服务 20% + Sandbox 40%；dedicated 模式: 常驻服务 30% + Sandbox 60%
SANDBOX_MEMORY_LIMIT=__SANDBOX_MEM__m
SANDBOX_CPU_LIMIT=__SANDBOX_CPU__

# ---- Agent 配置 ----
AGENT_MAX_ITERATIONS=50

# ---- 安全配置 ----
SECURITY_CONFIRMATION_MODE=false
# Agent Canvas LAN 访问（自动注入 session key）
AGENT_CANVAS_ALLOW_LAN_SESSION_KEY=true
# ============================================================
# ⚠️ 强烈建议设置 LOCAL_BACKEND_API_KEY（Web UI 鉴权）
# 不设置则 Web UI 无鉴权，任何能访问 8000 端口的人均可使用
# 请将下面一行取消注释并替换为强随机字符串（>=32 字符）
# ============================================================
# LOCAL_BACKEND_API_KEY=CHANGE_ME_TO_A_STRONG_SECRET
# 保护存储凭证的密钥
# OH_SECRET_KEY=your-oh-secret-key-here

# ---- 时区 ----
TZ=Asia/Shanghai
ENVEOF

    # 替换占位符（用 sed 避免变量展开问题）
    sed -i \
        -e "s|__STATE_DIR__|${state_dir}|g" \
        -e "s|__WORKSPACE_DIR__|${workspace_dir}|g" \
        -e "s|__SANDBOX_MEM__|${SANDBOX_MEM_MB}|g" \
        -e "s|__SANDBOX_CPU__|${SANDBOX_CPUS}|g" \
        "${env_file}"

    log_success ".env 文件已生成: ${env_file}"
    log_info "说明：LLM API Key 建议在 OpenHands Web UI 中配置，不要写入此文件"

    # LOCAL_BACKEND_API_KEY: 未设置则自动生成强随机密钥
    if [ -z "${LOCAL_BACKEND_API_KEY:-}" ]; then
        LOCAL_BACKEND_API_KEY=$(openssl rand -hex 32 2>/dev/null || head -c 32 /dev/urandom | xxd -p 2>/dev/null || echo "openhands-$(date +%s)-secret")
        sed -i "s|^# LOCAL_BACKEND_API_KEY=.*|LOCAL_BACKEND_API_KEY=${LOCAL_BACKEND_API_KEY}|" "${env_file}"
        log_success "LOCAL_BACKEND_API_KEY 已自动生成并写入 .env（Web UI 鉴权已启用）"
        log_info "生成的密钥: ${LOCAL_BACKEND_API_KEY}"
        log_info "请从 ${env_file} 中查看 LOCAL_BACKEND_API_KEY 的值"
        log_info "如需更换，请编辑 ${env_file} 修改 LOCAL_BACKEND_API_KEY"
    else
        log_success "LOCAL_BACKEND_API_KEY 已由用户设置"
    fi
}

# =============================================================================
# 4. 生成 docker-compose.yaml
# =============================================================================
generate_compose_file() {
    log_step "生成 docker-compose.yaml"

    local compose_file="${OPENHANDS_DIR}/docker-compose.yaml"

    cat > "${compose_file}" << 'COMPOSEEOF'
# =============================================================================
# OpenHands Docker Compose 生产级配置
# 基于官方部署命令：
#   docker run -it --rm -p 8000:8000 \
#     -v "$HOME/.openhands:/home/openhands/.openhands" \
#     -v "$PROJECTS_PATH:/projects" \
#     ghcr.io/openhands/agent-canvas:1.35.0
# 由部署脚本自动生成 - 请勿手动修改资源限制部分
# =============================================================================

services:
  openhands:
    image: ${OPENHANDS_IMAGE:-ghcr.m.daocloud.io/openhands/agent-canvas:${OPENHANDS_VERSION:-1.35.0}}
    container_name: openhands-app
    restart: unless-stopped
    pull_policy: missing
    stdin_open: true
    tty: true

    # ---- 端口映射（官方默认 8000）----
    ports:
      - "${OPENHANDS_PORT:-8000}:8000"

    # ---- 环境变量 ----
    environment:
      - LOG_ALL_EVENTS=${LOG_ALL_EVENTS:-true}
      - DEBUG=${DEBUG:-false}
      - TZ=${TZ:-Asia/Shanghai}
      # Docker API via docker-socket-proxy (not direct socket mount)
      - DOCKER_HOST=tcp://docker-proxy:2375
      # Sandbox 资源限制（OpenHands 会将这些限制应用到动态创建的 sandbox 容器）
      - SANDBOX_MEMORY_LIMIT=${SANDBOX_MEMORY_LIMIT}
      - SANDBOX_CPU_LIMIT=${SANDBOX_CPU_LIMIT}
      # Agent 配置
      - AGENT_MAX_ITERATIONS=${AGENT_MAX_ITERATIONS:-50}
      # Agent Canvas LAN 访问（自动注入 session key）
      - AGENT_CANVAS_ALLOW_LAN_SESSION_KEY=${AGENT_CANVAS_ALLOW_LAN_SESSION_KEY:-true}
      # 安全配置（生产环境建议设置）
      - LOCAL_BACKEND_API_KEY=${LOCAL_BACKEND_API_KEY:-}
      - OH_SECRET_KEY=${OH_SECRET_KEY:-}

    # ---- 依赖代理服务先启动 ----
    depends_on:
      docker-proxy:
        condition: service_started

    # ---- 资源限制（OpenHands 常驻服务，20% 宿主机资源）----
    deploy:
      resources:
        limits:
          cpus: '__APP_CPUS__'
          memory: __APP_MEM_LIMIT_MB__m
        reservations:
          cpus: '__APP_RESERVE_CPUS__'
          memory: __APP_MEM_MB__m

    # ---- 卷挂载 ----
    volumes:
      # Docker socket is NOT mounted directly — using docker-socket-proxy service instead.
      # OpenHands connects to Docker API via DOCKER_HOST=tcp://docker-proxy:2375.
      # OpenHands 状态目录（官方路径：/home/openhands/.openhands）
      - ${OPENHANDS_STATE_DIR:-./.openhands}:/home/openhands/.openhands
      # 项目工作目录（官方路径：/projects）
      - ${PROJECTS_PATH:-./workspace}:/projects

    # ---- 宿主网络配置 ----
    extra_hosts:
      - "host.docker.internal:host-gateway"

    # ---- 健康检查（agent-canvas 端口 8000）----
    # 使用 python3 检查（容器内一定有 python3），兼容 /alive、/health 和 /api/health
    healthcheck:
      test: ["CMD-SHELL", "python3 -c \"import urllib.request; urllib.request.urlopen('http://localhost:8000/alive')\" 2>/dev/null || python3 -c \"import urllib.request; urllib.request.urlopen('http://localhost:8000/health')\" 2>/dev/null || python3 -c \"import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')\" 2>/dev/null || exit 1"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 90s

    # ---- 日志轮转（防止磁盘占满）----
    logging:
      driver: json-file
      options:
        max-size: "100m"
        max-file: "3"

    # ---- 安全配置 ----
    security_opt:
      - no-new-privileges:true
    read_only: false

    # ---- 系统限制 ----
    ulimits:
      nofile:
        soft: 65536
        hard: 65536
      nproc:
        soft: 4096
        hard: 4096

# ---- Docker Socket Proxy (restricts Docker API access) ----
  docker-proxy:
    image: tecnativa/docker-socket-proxy:0.1
    environment:
      # Whitelist only the Docker API endpoints OpenHands sandbox needs
      - CONTAINERS=1
      - EXEC=1
      - IMAGES=1
      - POST=1
      - NETWORKS=0
      - VOLUMES=0
      - ALLOW_RESTARTS=0
      - AUTH=0
      - BUILD=0
      - COMMIT=0
      - CONFIGS=0
      - DISTRIBUTION=0
      - INFO=0
      - PLUGINS=0
      - SECRETS=0
      - SERVICES=0
      - SESSIONS=0
      - SWARM=0
      - SYSTEM=0
      - TASKS=0
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock:ro
    restart: unless-stopped
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "2"

# ---- 网络配置 ----
networks:
  default:
    name: openhands-network
    driver: bridge

COMPOSEEOF

    # 替换占位符（资源限制值由脚本计算得出，不在 .env 中）
    sed -i \
        -e "s|__APP_CPUS__|${APP_CPUS}|g" \
        -e "s|__APP_MEM_LIMIT_MB__|${APP_MEM_LIMIT_MB}|g" \
        -e "s|__APP_RESERVE_CPUS__|${APP_RESERVE_CPUS}|g" \
        -e "s|__APP_MEM_MB__|${APP_MEM_MB}|g" \
        "${compose_file}"

    log_success "docker-compose.yaml 已生成: ${compose_file}"
}

# =============================================================================
# 5. 验证配置文件
# =============================================================================
validate_config() {
    log_step "验证配置文件"

    local compose_file="${OPENHANDS_DIR}/docker-compose.yaml"
    local env_file="${OPENHANDS_DIR}/.env"

    if [[ ! -f "${compose_file}" ]]; then
        log_error "docker-compose.yaml 不存在: ${compose_file}"
        exit 1
    fi

    if [[ ! -f "${env_file}" ]]; then
        log_error ".env 文件不存在: ${env_file}"
        exit 1
    fi

    # 验证 docker-compose 语法
    cd "${OPENHANDS_DIR}"
    if ! docker compose config --quiet 2>&1; then
        log_error "docker-compose.yaml 语法错误"
        return 1
    fi

    # 检查是否还有未替换的占位符（__XXX__ 格式）
    local unresolved_vars
    unresolved_vars=$(grep -o '__[A-Z_]*__' "${compose_file}" 2>/dev/null | sort -u || true)
    if [[ -n "${unresolved_vars}" ]]; then
        log_warn "docker-compose.yaml 中存在未替换的占位符: ${unresolved_vars}"
        log_warn "请重新执行 deploy 或 reconfigure"
    fi

    log_success "配置文件验证通过"
}

# =============================================================================
# 5.1 预拉取镜像（多源自动降级）
# =============================================================================
prepull_images() {
    log_step "预拉取 OpenHands 镜像（多源自动降级）"

    cd "${OPENHANDS_DIR}"

    # 从 .env 读取版本号
    local oh_version
    oh_version=$(grep -oP '(?<=^OPENHANDS_VERSION=).*' .env 2>/dev/null | tr -d '\r' || echo "1.35.0")

    # 检查用户是否在 .env 中手动指定了镜像
    local user_oh_image
    user_oh_image=$(grep -oP '(?<=^OPENHANDS_IMAGE=).*' .env 2>/dev/null | grep -v '^#' | tr -d '\r' || echo "")

    # 读取 DOMESTIC_MIRROR 配置（控制是否优先使用国内源）
    local domestic_mirror
    domestic_mirror=$(grep -oP '(?<=^DOMESTIC_MIRROR=).*' .env 2>/dev/null | tr -d '\r' || echo "true")
    domestic_mirror="${domestic_mirror:-true}"

    # ---- 构建镜像源候选列表 ----
    # 官方镜像：ghcr.io/openhands/agent-canvas
    # DaoCloud 代理 ghcr.io 正确格式：ghcr.m.daocloud.io/（域名替换，非前缀添加）
    local oh_sources=()
    if [[ -n "${user_oh_image}" ]]; then
        oh_sources+=("${user_oh_image}")
        log_info "使用用户指定的 OpenHands 镜像: ${user_oh_image}"
    elif [[ "${domestic_mirror}" == "true" ]]; then
        # 国内模式：优先国内代理源
        # DaoCloud ghcr.io 代理（正确格式：ghcr.m.daocloud.io）
        oh_sources+=("ghcr.m.daocloud.io/openhands/agent-canvas:${oh_version}")
        # 华为云 SWR 镜像
        oh_sources+=("swr.cn-north-4.myhuaweicloud.com/ddn-k8s/ghcr.io/openhands/agent-canvas:${oh_version}")
        # 官方直连（需 DNS 配置支持）
        oh_sources+=("ghcr.io/openhands/agent-canvas:${oh_version}")
    else
        # 海外模式：直接使用官方源
        oh_sources+=("ghcr.io/openhands/agent-canvas:${oh_version}")
        # 备用：DaoCloud 代理
        oh_sources+=("ghcr.m.daocloud.io/openhands/agent-canvas:${oh_version}")
    fi

    # ---- 尝试拉取 OpenHands 主镜像 ----
    local oh_success_image=""
    log_info "尝试拉取 OpenHands 镜像（共 ${#oh_sources[@]} 个源）..."
    for source in "${oh_sources[@]}"; do
        log_info "  尝试: ${source}"
        if docker pull "${source}" 2>&1 | tail -5; then
            if docker image inspect "${source}" &> /dev/null; then
                oh_success_image="${source}"
                log_success "  成功拉取: ${source}"
                break
            fi
        fi
        log_warn "  失败，尝试下一个源..."
    done

    if [[ -z "${oh_success_image}" ]]; then
        log_error "所有镜像源均无法拉取 OpenHands 镜像"
        log_error "请检查网络或手动拉取后设置 OPENHANDS_IMAGE 环境变量"
        log_error "可尝试: docker pull ghcr.io/openhands/agent-canvas:${oh_version}"
        exit 1
    fi

    # ---- 更新 .env 中的镜像配置 ----
    # 先删除已有的未注释 OPENHANDS_IMAGE 行（避免多次部署后重复累积），再追加
    sed -i '/^OPENHANDS_IMAGE=/d' .env
    echo "OPENHANDS_IMAGE=${oh_success_image}" >> .env

    log_info "已将成功拉取的镜像地址写入 .env:"
    log_info "  OPENHANDS_IMAGE=${oh_success_image}"

    log_success "镜像预拉取完成"
}

# =============================================================================
# 6. 部署 OpenHands
# =============================================================================
deploy_openhands() {
    log_step "部署 OpenHands 服务"

    cd "${OPENHANDS_DIR}"

    # 显示即将使用的配置
    log_info "资源分配摘要："
    log_info "  宿主 CPU: ${CPU_CORES} 核"
    log_info "  宿主内存: ${TOTAL_MEM_MB} MB"
    log_info "  常驻服务 CPU 限制: ${APP_CPUS} 核 (预留 ${APP_RESERVE_CPUS} 核)"
    log_info "  常驻服务内存限制: ${APP_MEM_LIMIT_MB} MB (预留 ${APP_MEM_MB} MB)"
    log_info "  Sandbox CPU 限制: ${SANDBOX_CPUS} 核 (预留 ${SANDBOX_RESERVE_CPUS} 核)"
    log_info "  Sandbox 内存限制: ${SANDBOX_MEM_LIMIT_MB} MB (预留 ${SANDBOX_MEM_MB} MB)"

    # 创建必要的目录（与官方命令一致）
    mkdir -p "${OPENHANDS_DIR}/workspace"      # /projects 挂载源
    mkdir -p "${OPENHANDS_DIR}/.openhands"     # /home/openhands/.openhands 挂载源

    # Fix directory ownership: container openhands user UID=10001 needs write access
    # Use precise chown + chmod 770 instead of broad chmod 777
    local openhands_uid=10001
    if [[ -w "${OPENHANDS_DIR}/.openhands" ]]; then
        chown ${openhands_uid}:${openhands_uid} "${OPENHANDS_DIR}/.openhands" 2>/dev/null || true
        chmod 770 "${OPENHANDS_DIR}/.openhands" 2>/dev/null || true
    else
        sudo chown ${openhands_uid}:${openhands_uid} "${OPENHANDS_DIR}/.openhands" 2>/dev/null || true
        sudo chmod 770 "${OPENHANDS_DIR}/.openhands" 2>/dev/null || true
    fi
    if [[ -w "${OPENHANDS_DIR}/workspace" ]]; then
        chown ${openhands_uid}:${openhands_uid} "${OPENHANDS_DIR}/workspace" 2>/dev/null || true
        chmod 770 "${OPENHANDS_DIR}/workspace" 2>/dev/null || true
    else
        sudo chown ${openhands_uid}:${openhands_uid} "${OPENHANDS_DIR}/workspace" 2>/dev/null || true
        sudo chmod 770 "${OPENHANDS_DIR}/workspace" 2>/dev/null || true
    fi
    log_info "Set workspace and .openhands ownership to UID ${openhands_uid}, permissions 770"

    # 预拉取镜像（多源降级）
    prepull_images

    # 停止已有服务（如果存在）
    if docker compose ps &> /dev/null; then
        log_warn "检测到已有 OpenHands 服务，先停止..."
        docker compose down --remove-orphans 2>/dev/null || true
        sleep 2
    fi

    # 重新验证配置（.env 已更新）
    docker compose config --quiet 2>&1 || {
        log_error "配置文件验证失败（.env 更新后）"
        exit 1
    }

    # 启动服务
    log_info "正在启动 OpenHands ..."
    if docker compose up -d; then
        log_success "OpenHands 服务已启动"
    else
        log_error "OpenHands 启动失败，请检查日志"
        docker compose logs --tail=50 2>/dev/null || true
        exit 1
    fi

    # 等待服务就绪
    # 从 .env 读取端口（用户可能自定义了端口）
    local check_port
    check_port=$(grep -oP '(?<=^OPENHANDS_PORT=).*' .env 2>/dev/null | tr -d '\r' || echo "")
    check_port="${check_port:-${OPENHANDS_PORT:-8000}}"
    log_info "等待服务就绪 (端口 ${check_port})..."
    local max_wait=180
    local waited=0
    while [[ ${waited} -lt ${max_wait} ]]; do
        if curl -sf "http://localhost:${check_port}/alive" &> /dev/null || \
           curl -sf "http://localhost:${check_port}/health" &> /dev/null || \
           curl -sf "http://localhost:${check_port}/api/health" &> /dev/null; then
            log_success "OpenHands 服务就绪！"
            break
        fi
        sleep 5
        waited=$((waited + 5))
        if (( waited % 30 == 0 )); then
            log_info "  等待中... (${waited}/${max_wait}s)"
        fi
    done

    if [[ ${waited} -ge ${max_wait} ]]; then
        log_warn "服务就绪超时（${max_wait}s），但容器可能仍在启动中"
        log_info "查看日志: docker compose -f ${OPENHANDS_DIR}/docker-compose.yaml logs -f"
    fi

    # 显示访问信息
    local host_ip
    host_ip=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "<host-ip>")

    # 检测公网 IP（通过国内服务获取，超时 3 秒）
    local public_ip
    public_ip=$(curl -sf --connect-timeout 3 https://ipinfo.io/ip 2>/dev/null || \
                curl -sf --connect-timeout 3 https://ifconfig.me 2>/dev/null || \
                curl -sf --connect-timeout 3 https://myip.ipip.net 2>/dev/null | grep -oP '\d+\.\d+\.\d+\.\d+' || \
                echo "")

    echo ""
    log_success "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    log_success "  OpenHands 部署完成！"
    log_success "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    log_info "  内网访问: http://${host_ip}:${check_port}/canvas"
    if [[ -n "${public_ip}" && "${public_ip}" != "${host_ip}" ]]; then
        log_info "  公网访问: http://${public_ip}:${check_port}/canvas"
        log_warn "  公网访问需确保防火墙/安全组已放行端口 ${check_port}"
    fi
    log_info "  部署目录: ${OPENHANDS_DIR}"
    log_info "  配置文件: ${OPENHANDS_DIR}/docker-compose.yaml"
    log_info "  环境变量: ${OPENHANDS_DIR}/.env"
    echo ""
    log_warn "  重要提示：首次访问需在 Web UI 中配置 LLM API Key"
    log_warn "  API Key 不要写入 .env 文件，建议在 Web UI Settings 页面配置"
    echo ""
}

# =============================================================================
# 7. 停止服务
# =============================================================================
stop_openhands() {
    log_step "停止 OpenHands 服务"

    if [[ ! -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
        log_error "未找到 docker-compose.yaml，请先执行部署"
        exit 1
    fi

    cd "${OPENHANDS_DIR}"
    docker compose down
    log_success "OpenHands 服务已停止"
}

# =============================================================================
# 8. 启动服务（已停止时）
# =============================================================================
start_openhands() {
    log_step "启动 OpenHands 服务"

    if [[ ! -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
        log_error "未找到 docker-compose.yaml，请先执行部署"
        exit 1
    fi

    cd "${OPENHANDS_DIR}"
    docker compose up -d
    log_success "OpenHands 服务已启动"
}

# =============================================================================
# 9. 重启服务
# =============================================================================
restart_openhands() {
    log_step "重启 OpenHands 服务"

    if [[ ! -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
        log_error "未找到 docker-compose.yaml，请先执行部署"
        exit 1
    fi

    cd "${OPENHANDS_DIR}"
    docker compose restart
    log_success "OpenHands 服务已重启"
}

# =============================================================================
# 10. 查看服务状态
# =============================================================================
status_openhands() {
    log_step "查看 OpenHands 服务状态"

    if [[ ! -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
        log_warn "未找到 docker-compose.yaml，请先执行部署"
        return 1
    fi

    cd "${OPENHANDS_DIR}"
    docker compose ps

    echo ""
    log_info "资源使用情况："
    docker stats openhands-app --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}\t{{.PIDs}}" 2>/dev/null || log_warn "容器未运行"
}

# =============================================================================
# 11. 查看日志
# =============================================================================
logs_openhands() {
    log_step "查看 OpenHands 日志"

    if [[ ! -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
        log_error "未找到 docker-compose.yaml，请先执行部署"
        exit 1
    fi

    cd "${OPENHANDS_DIR}"
    local follow_flag=""
    if [[ "${1:-}" == "-f" ]]; then
        follow_flag="-f"
    fi
    docker compose logs ${follow_flag} --tail=100
}

# =============================================================================
# 12. 重新配置（更新资源分配）
# =============================================================================
reconfigure_openhands() {
    log_step "重新配置 OpenHands"

    log_warn "此操作将重新检测宿主机资源并更新配置文件，然后重启服务"
    read -r -p "确认继续？[y/N] " confirm
    if [[ "${confirm}" != "y" && "${confirm}" != "Y" ]]; then
        log_info "已取消"
        return 0
    fi

    detect_host_resources
    generate_env_file
    generate_compose_file
    prepull_images
    validate_config

    if [[ -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
        cd "${OPENHANDS_DIR}"
        # 停止旧服务
        docker compose down --remove-orphans 2>/dev/null || true
        sleep 2
        # 用新配置启动
        docker compose up -d
        log_success "服务已使用新配置重启"
    else
        log_warn "未找到现有配置，跳过启动步骤"
    fi

    log_success "重新配置完成"
}

# =============================================================================
# 13. 清理（移除所有部署文件和容器）
# =============================================================================
cleanup_openhands() {
    log_step "清理 OpenHands 部署"

    log_warn "此操作将停止并移除所有 OpenHands 容器、网络和卷"
    log_warn "但会保留 workspace 和 .openhands 数据"
    read -r -p "确认继续？[y/N] " confirm
    if [[ "${confirm}" != "y" && "${confirm}" != "Y" ]]; then
        log_info "已取消"
        return 0
    fi

    if [[ -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
        cd "${OPENHANDS_DIR}"
        docker compose down -v --remove-orphans 2>/dev/null || true
    fi

    log_info "如需完全删除，请手动执行："
    log_info "  rm -rf ${OPENHANDS_DIR}"
    log_success "清理完成"
}

# =============================================================================
# 14. 显示帮助信息
# =============================================================================
show_help() {
    cat << 'HELP_EOF'
OpenHands Docker Compose 生产级部署脚本（国内优化版）

用法: ./openhands.sh <command> [options]

命令:
  deploy       一键部署 OpenHands（默认命令，自动安装Docker + 配置国内镜像源）
  stop         停止 OpenHands 服务
  start        启动 OpenHands 服务（已停止时）
  restart      重启 OpenHands 服务
  status       查看服务状态与资源使用
  logs [-f]    查看服务日志（-f 实时跟踪）
  reconfigure  重新检测宿主机资源并更新配置
  validate     验证配置文件语法
  install-docker  仅安装/升级 Docker（不部署 OpenHands）
  help         显示此帮助信息

核心特性:
  - 自动检测并安装/升级 Docker Engine (要求 >= 20.10)
  - 自动安装 Docker Compose v2 插件 (要求 >= 2.0)
  - Docker 安装使用阿里云镜像源（避免 download.docker.com 超时）
  - Docker Compose 下载使用 DaoCloud/GHFast 国内代理（避免 GitHub 超时）
  - 自动配置国内 Docker Hub 镜像加速源（DaoCloud/毫秒/轩辕等，2025年验证可用）
  - OpenHands 镜像多源自动降级拉取（DaoCloud ghcr代理/华为云 SWR/官方直连）
  - 动态资源分配：支持 shared（60%）和 dedicated（90%）两种模式
  - 生产级配置：健康检查/日志轮转/重启策略

资源分配策略（通过 OPENHANDS_RESOURCE_MODE 控制）:
  - shared（默认，共驻部署）: OpenHands 占 60%（常驻 20% + Sandbox 40%），系统保留 40%
  - dedicated（专属部署）  : OpenHands 占 90%（常驻 30% + Sandbox 60%），系统保留 10%
  - 常驻服务与 Sandbox 按 1:2 内部比例分配

环境变量覆盖:
  OPENHANDS_PORT         服务端口 (默认: 8000)
  OPENHANDS_VERSION      OpenHands 版本 (默认: 1.35.0)
  DOMESTIC_MIRROR        使用国内镜像 (默认: true)
  OPENHANDS_IMAGE        自定义 OpenHands 镜像（覆盖默认值）
  OPENHANDS_RESOURCE_MODE  资源模式 (shared=60%, dedicated=90%, 默认: shared)

示例:
  # 一键部署（默认 shared 模式，OpenHands 占 60%）
  ./openhands.sh deploy

  # 专属部署（OpenHands 占 90% 资源）
  OPENHANDS_RESOURCE_MODE=dedicated ./openhands.sh deploy

  # 指定端口和版本
  OPENHANDS_PORT=8080 OPENHANDS_VERSION=1.35.0 ./openhands.sh deploy

  # 海外服务器使用官方镜像
  DOMESTIC_MIRROR=false ./openhands.sh deploy

  # 重新检测资源并更新配置（宿主机升级后使用）
  ./openhands.sh reconfigure

  # 查看实时日志
  ./openhands.sh logs -f

  # 仅安装 Docker 和配置镜像源（不部署 OpenHands）
  ./openhands.sh install-docker

HELP_EOF
}

# =============================================================================
# 主入口
# =============================================================================
main() {
    local command="${1:-deploy}"

    case "${command}" in
        deploy)
            preflight_check
            detect_host_resources
            generate_env_file
            generate_compose_file
            validate_config
            deploy_openhands
            ;;
        install-docker)
            preflight_check
            log_success "Docker 环境准备完成，可执行 ./openhands.sh deploy 进行部署"
            ;;
        stop)
            stop_openhands
            ;;
        start)
            start_openhands
            ;;
        restart)
            restart_openhands
            ;;
        status)
            status_openhands
            ;;
        logs)
            logs_openhands "${2:-}"
            ;;
        reconfigure)
            preflight_check
            reconfigure_openhands
            ;;
        validate)
            if [[ ! -f "${OPENHANDS_DIR}/docker-compose.yaml" ]]; then
                log_error "未找到 docker-compose.yaml，请先执行 deploy 或 reconfigure"
                exit 1
            fi
            validate_config
            ;;
        cleanup)
            cleanup_openhands
            ;;
        help|--help|-h)
            show_help
            ;;
        *)
            log_error "未知命令: ${command}"
            echo ""
            show_help
            exit 1
            ;;
    esac
}

# 执行主函数
main "$@"