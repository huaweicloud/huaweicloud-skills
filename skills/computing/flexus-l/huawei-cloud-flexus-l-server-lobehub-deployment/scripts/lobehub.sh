#!/bin/bash
# =============================================================================
# LobeHub (LobeChat) Docker Compose 生产级部署脚本
# 功能：通过 Docker Compose 一键部署 LobeHub，支持动态资源分配
# 资源分配模式（通过环境变量 LOBEHUB_RESOURCE_MODE 控制）:
#   - shared（默认）: LobeHub 服务栈占宿主机 60%，剩余 40% 保留给系统及共驻服务
#   - dedicated      : LobeHub 服务栈占宿主机 90%，剩余 10% 保留给系统（专属部署）
#
# 说明：
#   - 使用 LobeHub 官方安装脚本 (https://lobe.li/setup.sh) 生成配置
#   - 服务端数据库模式：LobeHub + PostgreSQL + Redis + RustFS + SearXNG
#   - 资源限制通过 docker-compose.override.yml 叠加
#
# 使用方法:
#   ./lobehub.sh deploy        # 一键部署（默认 shared 模式，60%）
#   LOBEHUB_RESOURCE_MODE=dedicated ./lobehub.sh deploy  # 专属部署（90%）
#   ./lobehub.sh stop          # 停止服务
#   ./lobehub.sh start         # 启动服务
#   ./lobehub.sh restart       # 重启服务
#   ./lobehub.sh status        # 查看状态
#   ./lobehub.sh logs [-f]     # 查看日志
#   ./lobehub.sh reconfigure   # 重新配置资源
#   ./lobehub.sh validate      # 验证配置
# =============================================================================

set -euo pipefail

# ---- Default environment variables (prevent unbound variable errors with set -u) ----
: "${LOBEHUB_PORT:=3210}"
: "${LOBEHUB_VERSION:=}"
: "${DOMESTIC_MIRROR:=true}"
: "${LOBEHUB_RESOURCE_MODE:=shared}"
: "${LOBEHUB_DEPLOY_MODE:=1}"
: "${LOBEHUB_PUBLIC_IP:=}"
: "${LOBEHUB_SETUP_URL:=}"
: "${LOBEHUB_SOURCE_URL:=}"
: "${LOBEHUB_SETUP_SHA256:=}"
: "${TZ:=Asia/Shanghai}"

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
LOBEHUB_DIR="${DEPLOY_DIR}/lobehub-deploy"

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
# 1.1 工具函数：判断是否为私有/内网 IP
# 说明：华为云 Flexus L 等 EIP 架构实例，公网 IP 通过 NAT 映射，不落在网卡上，
#       `hostname -I` 只能拿到内网地址（如 192.168.x.x）。因此必须显式探测公网 IP，
#       否则 APP_URL 会写成内网地址，导致浏览器访问时被 302 重定向到不可达的内网 IP。
# =============================================================================
is_private_ip() {
    local ip="$1"
    [[ -z "${ip}" ]] && return 1
    # RFC1918 私有地址段 + 链路本地 + 回环
    case "${ip}" in
        10.*|192.168.*|127.*|169.254.*) return 0 ;;
        172.1[6-9].*|172.2[0-9].*|172.3[0-1].*) return 0 ;;
        *) return 1 ;;
    esac
}

# 校验是否为合法的公网 IPv4
is_valid_public_ipv4() {
    local ip="$1"
    [[ "${ip}" =~ ^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]] || return 1
    is_private_ip "${ip}" && return 1
    return 0
}

# 探测本机公网 IP（多源回退）
# 优先级：LOBEHUB_PUBLIC_IP 环境变量 > 多个 IP 查询服务 > 空
detect_public_ip() {
    # 1. 环境变量显式指定（最高优先级，便于离线/内网环境手工指定）
    if [[ -n "${LOBEHUB_PUBLIC_IP}" ]]; then
        if is_valid_public_ipv4 "${LOBEHUB_PUBLIC_IP}"; then
            echo "${LOBEHUB_PUBLIC_IP}"
            return 0
        fi
        log_warn "LOBEHUB_PUBLIC_IP=${LOBEHUB_PUBLIC_IP} 不是合法公网 IPv4，忽略该值" >&2
    fi

    # 2. 多源探测
    local ip service
    for service in "https://ifconfig.me/ip" "https://api.ipify.org" "https://ip.sb" "https://icanhazip.com"; do
        ip=$(curl -fsSL --connect-timeout 3 --max-time 5 "${service}" 2>/dev/null | tr -d '\r\n' || true)
        if is_valid_public_ipv4 "${ip}"; then
            echo "${ip}"
            return 0
        fi
    done

    # 3. 探测失败，返回空
    return 1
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
                log_error "无法获取发行版代号，无法通过 apt 安装 Docker"
                log_error "请手动安装 Docker 后重试: sudo apt-get install docker-ce docker-ce-cli containerd.io docker-compose-plugin"
                exit 1
            fi
            log_info "检测到 Debian/Ubuntu 系发行版 (${os_id} ${os_codename})，使用阿里云镜像源安装..."
            # 使用阿里云镜像源安装 Docker（避免 download.docker.com 国内超时）
            sudo apt-get update -qq
            sudo apt-get install -y -qq ca-certificates curl gnupg
            # 添加阿里云 Docker GPG 密钥（区分 ubuntu/debian 路径）
            sudo install -m 0755 -d /etc/apt/keyrings
            # 尝试多个镜像源下载 GPG 密钥（带重试，避免单点失败）
            local gpg_downloaded=false
            for gpg_url in \
                "https://mirrors.aliyun.com/docker-ce/linux/${os_id}/gpg" \
                "https://mirrors.tencent.com/docker-ce/linux/${os_id}/gpg" \
                "https://download.docker.com/linux/${os_id}/gpg"; do
                log_info "尝试下载 GPG 密钥: ${gpg_url}"
                local gpg_tmp
                gpg_tmp=$(mktemp)
                curl -fsSL --connect-timeout 10 --retry 3 --retry-delay 2 "${gpg_url}" -o "${gpg_tmp}" 2>/dev/null
                sudo gpg --batch --yes --dearmor -o /etc/apt/keyrings/docker.gpg "${gpg_tmp}" 2>/dev/null
                rm -f "${gpg_tmp}" 2>/dev/null
                if [[ -s /etc/apt/keyrings/docker.gpg ]]; then
                    log_success "GPG 密钥下载成功"
                    gpg_downloaded=true
                    break
                fi
            done
            if [[ "${gpg_downloaded}" != "true" ]]; then
                log_error "所有 GPG 密钥源均下载失败"
                exit 1
            fi
            sudo chmod a+r /etc/apt/keyrings/docker.gpg
            # 添加阿里云 Docker apt 源（区分 ubuntu/debian 路径，使用发行版代号和正确的架构名）
            local apt_src_tmp
            apt_src_tmp=$(mktemp)
            echo "deb [arch=${apt_arch} signed-by=/etc/apt/keyrings/docker.gpg] https://mirrors.aliyun.com/docker-ce/linux/${os_id} ${os_codename} stable" > "${apt_src_tmp}"
            sudo cp "${apt_src_tmp}" /etc/apt/sources.list.d/docker.list
            rm -f "${apt_src_tmp}"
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
            log_error "不支持的发行版 ${os_id}，无法自动安装 Docker"
            log_error "请手动安装 Docker 后重试"
            exit 1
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

    # 通过 apt 升级 Docker（避免远程脚本执行）
    sudo apt-get update -qq
    sudo apt-get install -y -qq --only-upgrade docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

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
        "https://docker.m.daocloud.io/https://github.com/docker/compose/releases/download/${compose_version}/docker-compose-linux-${os_arch}"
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

    # 国内可靠的 Docker Hub 镜像加速源（2026年9月实测可用，按优先级排序）
    # 注意：
    #   - registry-mirrors 仅对 Docker Hub (docker.io) 生效
    #   - LobeHub 官方镜像在 Docker Hub（lobehub/lobehub），registry-mirrors 可直接加速
    #   - 同时配置 DNS（8.8.8.8 / 114.114.114.114）解决部分域名解析失败问题
    local mirror_list='[
    "https://docker.m.daocloud.io",
    "https://docker.1ms.run",
    "https://docker.xuanyuan.me",
    "https://docker.1panel.live",
    "https://hub.rat.dev",
    "https://docker-proxy.007.one",
    "https://dockerproxy.com"
  ]'

    # 完整的 daemon.json 配置
    # 注意：添加 DNS 配置解决 API 域名解析失败问题（OpenAI/Anthropic 等）
    local proxy_config='{
    "registry-mirrors": '"${mirror_list}"',
    "dns": ["114.114.114.114", "8.8.8.8"],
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
            log_warn "检测到已有其他 registry-mirrors 配置，将覆盖为国内镜像源配置..."
            log_warn "现有配置已备份，如需保留原有镜像源，请在部署后手动合并"
        fi
    else
        log_info "创建新的 Docker 配置文件..."
        sudo mkdir -p /etc/docker
    fi

    if [[ "${needs_update}" == "true" ]]; then
        # 写入新配置
        local daemon_tmp
        daemon_tmp=$(mktemp)
        echo "${proxy_config}" > "${daemon_tmp}"
        sudo cp "${daemon_tmp}" "${daemon_json}"
        rm -f "${daemon_tmp}"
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
        log_error "请手动升级: sudo apt-get update && sudo apt-get install --only-upgrade docker-ce docker-ce-cli containerd.io"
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
# 8. 宿主机资源检测
# 说明：LobeHub 服务端数据库模式资源分配由 LOBEHUB_RESOURCE_MODE 控制
#   shared（默认）: LobeHub 占 60%，系统保留 40%（与共驻服务共存）
#   dedicated      : LobeHub 占 90%，系统保留 10%（专属部署）
# 服务拆分（按总占比等比例缩放）:
#   lobe       (主应用)    : 60% × total_ratio
#   postgresql (数据库)    : 20% × total_ratio
#   redis      (缓存)      :  8% × total_ratio
#   rustfs     (S3存储)    :  8% × total_ratio
#   searxng    (搜索引擎)  :  4% × total_ratio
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
    # shared  (默认): LobeHub 占 60%，系统保留 40%
    # dedicated      : LobeHub 占 90%，系统保留 10%
    local resource_mode="${LOBEHUB_RESOURCE_MODE:-shared}"
    local total_ratio
    if [[ "${resource_mode}" == "dedicated" ]]; then
        total_ratio=90
        log_info "资源分配模式: dedicated（专属部署，LobeHub 占 90%）"
    else
        total_ratio=60
        log_info "资源分配模式: shared（共驻部署，LobeHub 占 60%）"
    fi

    # 各服务占 LobeHub 栈内部的比例（等比例缩放到 total_ratio）
    # lobe=60%, pg=20%, redis=8%, rustfs=8%, searxng=4%
    # 转为整数供后续 bash 算术使用
    local lobe_ratio pg_ratio redis_ratio rustfs_ratio searxng_ratio
    lobe_ratio=$(float_calc "${total_ratio} * 60 / 100" | awk '{printf "%.0f", $1}')
    pg_ratio=$(float_calc "${total_ratio} * 20 / 100" | awk '{printf "%.0f", $1}')
    redis_ratio=$(float_calc "${total_ratio} * 8 / 100" | awk '{printf "%.0f", $1}')
    rustfs_ratio=$(float_calc "${total_ratio} * 8 / 100" | awk '{printf "%.0f", $1}')
    searxng_ratio=$(float_calc "${total_ratio} * 4 / 100" | awk '{printf "%.0f", $1}')

    # 计算各服务的 CPU 分配
    local lobe_cpus pg_cpus redis_cpus rustfs_cpus searxng_cpus
    lobe_cpus=$(float_calc "${cpu_cores} * ${lobe_ratio} / 100")
    pg_cpus=$(float_calc "${cpu_cores} * ${pg_ratio} / 100")
    redis_cpus=$(float_calc "${cpu_cores} * ${redis_ratio} / 100")
    rustfs_cpus=$(float_calc "${cpu_cores} * ${rustfs_ratio} / 100")
    searxng_cpus=$(float_calc "${cpu_cores} * ${searxng_ratio} / 100")

    # 计算各服务的内存分配（MB）
    local lobe_mem_mb pg_mem_mb redis_mem_mb rustfs_mem_mb searxng_mem_mb
    lobe_mem_mb=$((total_mem_mb * lobe_ratio / 100))
    pg_mem_mb=$((total_mem_mb * pg_ratio / 100))
    redis_mem_mb=$((total_mem_mb * redis_ratio / 100))
    rustfs_mem_mb=$((total_mem_mb * rustfs_ratio / 100))
    searxng_mem_mb=$((total_mem_mb * searxng_ratio / 100))

    # 内存安全检查：确保各服务至少有最低内存
    # （这些保底值在小内存机器上可能让总量超过预期比例，后续会做总量校验）
    [[ ${lobe_mem_mb} -lt 512 ]] && lobe_mem_mb=512
    [[ ${pg_mem_mb} -lt 256 ]] && pg_mem_mb=256
    [[ ${redis_mem_mb} -lt 128 ]] && redis_mem_mb=128
    [[ ${rustfs_mem_mb} -lt 128 ]] && rustfs_mem_mb=128
    [[ ${searxng_mem_mb} -lt 128 ]] && searxng_mem_mb=128

    # 安全上限：所有容器内存限制之和不得超过物理内存的 90%
    # （留出 10% 给内核、Docker 守护进程、缓存和其他进程，防止 OOM）
    local max_total_mem_mb=$((total_mem_mb * 90 / 100))
    local current_total_mem_mb=$((lobe_mem_mb + pg_mem_mb + redis_mem_mb + rustfs_mem_mb + searxng_mem_mb))

    if [[ ${current_total_mem_mb} -gt ${max_total_mem_mb} ]]; then
        log_warn "内存分配总量 (${current_total_mem_mb}MB) 超过物理内存的 90% (${max_total_mem_mb}MB)，按比例缩减"
        local scale_factor
        scale_factor=$(float_calc "${max_total_mem_mb} / ${current_total_mem_mb}")
        lobe_mem_mb=$(float_calc "${lobe_mem_mb} * ${scale_factor}" | awk '{printf "%.0f", $1}')
        pg_mem_mb=$(float_calc "${pg_mem_mb} * ${scale_factor}" | awk '{printf "%.0f", $1}')
        redis_mem_mb=$(float_calc "${redis_mem_mb} * ${scale_factor}" | awk '{printf "%.0f", $1}')
        rustfs_mem_mb=$(float_calc "${rustfs_mem_mb} * ${scale_factor}" | awk '{printf "%.0f", $1}')
        searxng_mem_mb=$(float_calc "${searxng_mem_mb} * ${scale_factor}" | awk '{printf "%.0f", $1}')
        current_total_mem_mb=$((lobe_mem_mb + pg_mem_mb + redis_mem_mb + rustfs_mem_mb + searxng_mem_mb))
        log_info "缩减后内存分配总量: ${current_total_mem_mb}MB"
    fi

    # 缩减后检查各服务是否低于最低内存要求，给出警告
    if [[ ${lobe_mem_mb} -lt 256 ]]; then
        log_warn "lobe 主应用内存仅 ${lobe_mem_mb}MB（建议 >=512MB），可能影响稳定性"
    fi
    if [[ ${pg_mem_mb} -lt 128 ]]; then
        log_warn "postgresql 内存仅 ${pg_mem_mb}MB（建议 >=256MB），数据库可能不稳定"
    fi

    # 内存上限 = 分配量本身（硬上限 = 软保证，不额外加 buffer）
    # 这样所有容器的硬限制之和 <= 物理内存的 90%，不会触发宿主机 OOM
    local lobe_mem_limit pg_mem_limit redis_mem_limit rustfs_mem_limit searxng_mem_limit
    lobe_mem_limit=${lobe_mem_mb}
    pg_mem_limit=${pg_mem_mb}
    redis_mem_limit=${redis_mem_mb}
    rustfs_mem_limit=${rustfs_mem_mb}
    searxng_mem_limit=${searxng_mem_mb}

    # 计算 CPU 预留量（50% 的限制值）
    local lobe_reserve_cpus pg_reserve_cpus redis_reserve_cpus rustfs_reserve_cpus searxng_reserve_cpus
    lobe_reserve_cpus=$(float_calc "${lobe_cpus} * 50 / 100")
    pg_reserve_cpus=$(float_calc "${pg_cpus} * 50 / 100")
    redis_reserve_cpus=$(float_calc "${redis_cpus} * 50 / 100")
    rustfs_reserve_cpus=$(float_calc "${rustfs_cpus} * 50 / 100")
    searxng_reserve_cpus=$(float_calc "${searxng_cpus} * 50 / 100")

    # 预留系统资源摘要
    local reserve_cpus
    reserve_cpus=$(float_calc "${cpu_cores} - ${cpu_cores} * ${total_ratio} / 100")
    local reserve_mem_mb=$((total_mem_mb - lobe_mem_mb - pg_mem_mb - redis_mem_mb - rustfs_mem_mb - searxng_mem_mb))

    # 导出变量供后续使用
    export CPU_CORES=${cpu_cores}
    export TOTAL_MEM_MB=${total_mem_mb}
    export LOBE_CPUS=${lobe_cpus} LOBE_RESERVE_CPUS=${lobe_reserve_cpus} LOBE_MEM_MB=${lobe_mem_mb} LOBE_MEM_LIMIT=${lobe_mem_limit}
    export PG_CPUS=${pg_cpus} PG_RESERVE_CPUS=${pg_reserve_cpus} PG_MEM_MB=${pg_mem_mb} PG_MEM_LIMIT=${pg_mem_limit}
    export REDIS_CPUS=${redis_cpus} REDIS_RESERVE_CPUS=${redis_reserve_cpus} REDIS_MEM_MB=${redis_mem_mb} REDIS_MEM_LIMIT=${redis_mem_limit}
    export RUSTFS_CPUS=${rustfs_cpus} RUSTFS_RESERVE_CPUS=${rustfs_reserve_cpus} RUSTFS_MEM_MB=${rustfs_mem_mb} RUSTFS_MEM_LIMIT=${rustfs_mem_limit}
    export SEARXNG_CPUS=${searxng_cpus} SEARXNG_RESERVE_CPUS=${searxng_reserve_cpus} SEARXNG_MEM_MB=${searxng_mem_mb} SEARXNG_MEM_LIMIT=${searxng_mem_limit}

    log_info "资源分配结果（LobeHub 服务端数据库模式，共 ${total_ratio}%，模式: ${resource_mode}）："
    log_info "  lobe       (主应用):   CPU=${LOBE_CPUS}核, 内存=${LOBE_MEM_MB}MB"
    log_info "  postgresql (数据库):   CPU=${PG_CPUS}核, 内存=${PG_MEM_MB}MB"
    log_info "  redis      (缓存):     CPU=${REDIS_CPUS}核, 内存=${REDIS_MEM_MB}MB"
    log_info "  rustfs     (S3存储):   CPU=${RUSTFS_CPUS}核, 内存=${RUSTFS_MEM_MB}MB"
    log_info "  searxng    (搜索):      CPU=${SEARXNG_CPUS}核, 内存=${SEARXNG_MEM_MB}MB"
    log_info "  容器内存限制总和:        ${current_total_mem_mb}MB (物理内存 ${total_mem_mb}MB 的 $((current_total_mem_mb * 100 / total_mem_mb))%)"
    log_info "  预留系统资源:           CPU=${reserve_cpus}核, 内存=${reserve_mem_mb}MB"

    log_success "资源检测完成"
}

# =============================================================================
# 8.5 校验 .env 中的 URL 变量不含内网地址
# 说明：APP_URL / S3_ENDPOINT / AGENT_GATEWAY_URL 若被写成内网 IP，浏览器从公网
#       访问时会被 302 重定向到不可达的私有地址。此处在部署后立即拦截该问题。
# =============================================================================
verify_env_no_private_ip() {
    local env_file="${LOBEHUB_DIR}/.env"
    [[ -f "${env_file}" ]] || return 0

    local var value ip bad=0
    for var in APP_URL S3_ENDPOINT AGENT_GATEWAY_URL; do
        # 取变量值（去掉可能的引号与回车）
        value=$(grep -E "^${var}=" "${env_file}" 2>/dev/null | head -1 | cut -d= -f2- | tr -d '\r"' || true)
        [[ -z "${value}" ]] && continue
        # 从 URL 中提取 host 部分
        ip=$(echo "${value}" | sed -E 's#^[a-zA-Z]+://##; s#[:/].*$##')
        if is_private_ip "${ip}"; then
            log_error "${var} 指向内网地址: ${value}"
            bad=1
        fi
    done

    if [[ ${bad} -eq 1 ]]; then
        log_error "配置文件中的 URL 使用了内网地址，公网访问将被重定向到不可达的 IP"
        log_error "请执行以下修复（将 <公网IP> 替换为实例公网 IP）："
        log_error "  sed -i 's#^APP_URL=.*#APP_URL=http://<公网IP>:${LOBEHUB_PORT}#' ${env_file}"
        log_error "  sed -i 's#^S3_ENDPOINT=.*#S3_ENDPOINT=http://<公网IP>:9000#' ${env_file}"
        log_error "  sed -i 's#^AGENT_GATEWAY_URL=.*#AGENT_GATEWAY_URL=http://<公网IP>:8787#' ${env_file}"
        log_error "  cd ${LOBEHUB_DIR} && docker compose up -d"
        return 1
    fi

    log_success ".env URL 校验通过（未发现内网地址）"
    return 0
}

# =============================================================================
# 8.6 检查首页响应头中的跳转目标是否指向内网地址
# 说明：`curl localhost:3210` 返回 200 只能证明容器活着，无法发现 APP_URL 配置
#       错误。LobeHub 首页会 302 到 ${APP_URL}/signin，此处直接解析 Location 头，
#       把“本地正常但公网打不开”的问题在部署阶段暴露出来。
# =============================================================================
check_redirect_target() {
    local port="${1:-3210}"
    local location target_host

    location=$(curl -s -o /dev/null -D - --max-time 10 "http://localhost:${port}/" 2>/dev/null \
        | tr -d '\r' | grep -i '^location:' | head -1 | cut -d' ' -f2- || true)

    if [[ -z "${location}" ]]; then
        log_info "首页未返回 Location 跳转（可能直接返回 200），跳过跳转目标检查"
        return 0
    fi

    target_host=$(echo "${location}" | sed -E 's#^[a-zA-Z]+://##; s#[:/].*$##')
    if is_private_ip "${target_host}"; then
        log_error "首页跳转目标为内网地址: ${location}"
        log_error "这会导致公网访问被重定向到不可达的 IP，请修正 .env 中的 APP_URL 后重启服务"
        return 1
    fi

    log_success "首页跳转目标正常: ${location}"
    return 0
}

# =============================================================================
# 9. 运行 LobeHub 官方安装脚本
# 说明：使用 https://lobe.li/setup.sh 自动生成 docker-compose.yml 和 .env
#       脚本会自动生成安全密钥并初始化数据库
# =============================================================================
run_official_setup() {
    log_step "运行 LobeHub 官方安装脚本"

    mkdir -p "${LOBEHUB_DIR}"
    cd "${LOBEHUB_DIR}"

    # 如果已存在 data 目录，说明已安装过
    if [[ -d "data" ]] || [[ -d "s3_data" ]] || [[ -f "docker-compose.yml" ]]; then
        log_warn "检测到已有 LobeHub 部署配置，跳过安装脚本"
        log_info "如需重新安装，请先执行 cleanup"
        return 0
    fi

    # 下载官方安装脚本
    local setup_script
    setup_script=$(mktemp)
    log_info "下载 LobeHub 官方安装脚本..."

    # setup.sh 下载源（按优先级排序，多源冗余）
    # lobe.li 背后 302 到 raw.githubusercontent.com，国内实例可能不通
    # 优先用用户自定义源，其次尝试国内 GitHub 代理，最后直连
    local setup_urls=(
        "https://lobe.li/setup.sh"
        "https://docker.m.daocloud.io/https://raw.githubusercontent.com/lobehub/lobehub/main/docker-compose/setup.sh"
        "https://ghfast.top/https://raw.githubusercontent.com/lobehub/lobehub/main/docker-compose/setup.sh"
        "https://raw.githubusercontent.com/lobehub/lobehub/main/docker-compose/setup.sh"
    )
    # 用户可通过 LOBEHUB_SETUP_URL 指定自定义源（如内网镜像）
    if [[ -n "${LOBEHUB_SETUP_URL}" ]]; then
        setup_urls=("${LOBEHUB_SETUP_URL}")
    fi

    local setup_url
    local setup_downloaded=false
    for setup_url in "${setup_urls[@]}"; do
        log_info "尝试下载: ${setup_url}"
        if curl -fsSL --connect-timeout 15 --max-time 60 "${setup_url}" -o "${setup_script}" 2>/dev/null; then
            setup_downloaded=true
            log_info "下载成功（来源: ${setup_url}）"
            break
        fi
    done

    if ! ${setup_downloaded}; then
        log_error "无法从任何源下载 LobeHub 官方安装脚本"
        log_error "已尝试: ${setup_urls[*]}"
        log_error "请通过以下任一方式解决："
        log_error "  1. 设置环境变量 LOBEHUB_SETUP_URL=<可访问的 setup.sh URL>"
        log_error "  2. 将 setup.sh 手动放置到实例 /tmp/lobehub_setup.sh 后设置 LOBEHUB_SETUP_URL=file:///tmp/lobehub_setup.sh"
        log_error "  3. 检查实例网络安全组出站规则（需放行 HTTPS 443）"
        rm -f "${setup_script}"
        exit 1
    fi

    # 校验下载的脚本完整性
    local setup_size
    setup_size=$(wc -c < "${setup_script}" 2>/dev/null || echo 0)
    if [[ "${setup_size}" -lt 1024 ]]; then
        log_error "下载的安装脚本异常（大小 ${setup_size} 字节，预期 > 1024），可能被篡改或网络中断"
        rm -f "${setup_script}"
        exit 1
    fi
    if ! grep -qE 'docker|compose|lobehub' "${setup_script}" 2>/dev/null; then
        log_error "下载的安装脚本内容校验失败（未包含预期的 docker/lobehub 关键字），可能被篡改"
        rm -f "${setup_script}"
        exit 1
    fi
    log_info "安装脚本校验通过（大小 ${setup_size} 字节）"

    # sha256 完整性校验
    local setup_sha256
    setup_sha256=$(sha256sum "${setup_script}" 2>/dev/null | awk '{print $1}')
    if [[ -n "${LOBEHUB_SETUP_SHA256}" ]]; then
        if [[ "${setup_sha256}" != "${LOBEHUB_SETUP_SHA256}" ]]; then
            log_error "安装脚本 sha256 校验失败：预期 ${LOBEHUB_SETUP_SHA256}，实际 ${setup_sha256}"
            log_error "可能是 setup.sh 上游已更新，请确认后更新 LOBEHUB_SETUP_SHA256"
            rm -f "${setup_script}"
            exit 1
        fi
        log_info "sha256 校验通过（与预设值一致）"
    else
        log_warn "未设置 LOBEHUB_SETUP_SHA256，自动采用本次下载的 sha256: ${setup_sha256}"
        log_warn "如需固定版本，下次部署前设置: export LOBEHUB_SETUP_SHA256=${setup_sha256}"
    fi

    # 自动应答执行官方脚本
    # 部署模式: 1=端口模式（IP访问），2=本地模式
    # 密钥重新生成: y
    # 数据库初始化: y
    local deploy_mode="${LOBEHUB_DEPLOY_MODE:-1}"

    # setup.sh 内部用 SOURCE_URL 下载 docker-compose.yml 等子文件，
    # 默认指向 raw.githubusercontent.com，国内实例可能不通。
    # 通过 --url 参数让 setup.sh 内部也走代理。
    local setup_source_url=""
    local setup_url_args=""
    if [[ -n "${LOBEHUB_SOURCE_URL}" ]]; then
        setup_source_url="${LOBEHUB_SOURCE_URL}"
        setup_url_args="--url ${setup_source_url}"
    elif [[ "${setup_url}" == *"docker.m.daocloud.io"* ]]; then
        setup_source_url="https://docker.m.daocloud.io/https://raw.githubusercontent.com/lobehub/lobehub/main/docker-compose"
        setup_url_args="--url ${setup_source_url}"
    elif [[ "${setup_url}" == *"ghfast.top"* ]]; then
        setup_source_url="https://ghfast.top/https://raw.githubusercontent.com/lobehub/lobehub/main/docker-compose"
        setup_url_args="--url ${setup_source_url}"
    fi
    if [[ -n "${setup_url_args}" ]]; then
        log_info "setup.sh 内部下载源: ${setup_source_url:-默认(raw.githubusercontent.com)}"
    fi

    if [[ "${deploy_mode}" == "2" ]]; then
        # 本地模式（localhost 访问，无需公网 IP）
        log_info "执行官方安装脚本（部署模式=2 本地模式）..."
        printf '2\ny\ny\n' | LANGUAGE=zh_CN bash "${setup_script}" ${setup_url_args} || {
            log_error "LobeHub 官方安装脚本执行失败"
            rm -f "${setup_script}"
            exit 1
        }
    else
        # 端口模式：必须显式提供公网 IP。
        # 官方脚本用 `hostname -I | awk '{print $1}'` 自动检测 IP，在华为云 Flexus L
        # 这类 EIP 架构的实例上只能取到内网地址（如 192.168.x.x）。虽然官方脚本检测到
        # 私有 IP 时会打印提示，但需要用户手动输入公网 IP 才会纠正——此前的实现用一个
        # 空行跳过了该提问，导致 APP_URL/S3_ENDPOINT/AGENT_GATEWAY_URL 全部写成内网
        # 地址，用户从公网访问首页时会被 302 重定向到不可达的内网 IP。
        local detected_ip detected_public_ip
        detected_ip=$(hostname -I 2>/dev/null | awk '{print $1}' || true)

        if is_private_ip "${detected_ip}"; then
            log_warn "检测到本机主 IP 为私有地址: ${detected_ip}（EIP/NAT 架构典型情况）"
        fi

        if detected_public_ip=$(detect_public_ip); then
            log_success "探测到公网 IP: ${detected_public_ip}"
        else
            detected_public_ip=""
        fi

        if [[ -z "${detected_public_ip}" ]]; then
            # 无法探测公网 IP：不要静默使用内网 IP，直接失败并给出明确指引
            log_error "无法探测公网 IP，端口模式下无法生成可外部访问的 APP_URL"
            log_error "本机检测到的 IP: ${detected_ip:-<未检测到>}"
            log_error "请通过以下任一方式指定公网 IP 后重新部署："
            log_error "  1. 设置环境变量 LOBEHUB_PUBLIC_IP=<公网IP> 后重新执行"
            log_error "  2. 改用本地模式: LOBEHUB_DEPLOY_MODE=2"
            rm -f "${setup_script}"
            exit 1
        fi

        # 用公网 IP 应答官方脚本的 IP 提问（第一个空行位置不再留空）
        log_info "执行官方安装脚本（部署模式=1 端口模式，主机=${detected_public_ip}）..."
        printf '1\n%s\ny\ny\n' "${detected_public_ip}" | LANGUAGE=zh_CN bash "${setup_script}" ${setup_url_args} || {
            log_error "LobeHub 官方安装脚本执行失败"
            rm -f "${setup_script}"
            exit 1
        }
    fi

    rm -f "${setup_script}"
    log_success "LobeHub 官方安装脚本执行完成"

    # 事后校验：确保 .env 中的 URL 不含内网地址
    verify_env_no_private_ip

    # 显示生成的文件
    log_info "已生成配置文件："
    ls -la "${LOBEHUB_DIR}"/*.yml "${LOBEHUB_DIR}"/.env 2>/dev/null || true
}

# =============================================================================
# 9.1 修补 SearXNG 引擎配置
# 说明：SearXNG 即使引擎 disabled: true 仍会调用 setup()，部分引擎因缺少
#       必要配置（如 annas archive 缺 base_url）或依赖（如 ahmia 需 Tor）
#       会在启动时打印 ERROR 日志。这些错误不影响 LobeHub 功能，但为了
#       日志干净，此处将问题引擎整块注释掉，使其不被加载。
# =============================================================================
patch_searxng_settings() {
    local settings_file="${LOBEHUB_DIR}/searxng-settings.yml"

    if [[ ! -f "${settings_file}" ]]; then
        log_warn "未找到 searxng-settings.yml，跳过 SearXNG 引擎补丁"
        return 0
    fi

    # 检查是否已打过补丁（避免重复处理）
    if grep -q "# - name: annas archive" "${settings_file}" 2>/dev/null; then
        log_info "SearXNG 引擎补丁已应用，跳过"
        return 0
    fi

    log_info "修补 SearXNG 引擎配置（注释掉 annas archive / ahmia / ask）..."

    # 备份原文件
    cp "${settings_file}" "${settings_file}.bak.$(date +%Y%m%d%H%M%S)"

    # 用 awk 注释掉三个问题引擎的整个配置块
    # 逻辑：
    #   1. 遇到问题引擎的 "  - name: xxx" 行 → 进入 skip 模式
    #   2. skip 期间的所有行加 "  # " 前缀输出
    #   3. 遇到下一个 "  - name:" 或顶层键（无缩进）时退出 skip
    local tmp_file
    tmp_file=$(mktemp)
    awk '
        BEGIN { skip=0 }
        # 问题引擎开始：进入 skip
        /^  - name: annas archive$/ { skip=1 }
        /^  - name: ahmia$/         { skip=1 }
        /^  - name: ask$/           { skip=1 }
        # 遇到下一个引擎或顶层键：退出 skip（排除问题引擎自身）
        skip && (/^  - name:/ || /^[a-z]/) \
            && !/annas archive/ && !/ahmia/ && !/^  - name: ask$/ { skip=0 }
        # 输出
        skip { print "  # " $0; next }
        { print }
    ' "${settings_file}" > "${tmp_file}"

    mv "${tmp_file}" "${settings_file}"
    log_success "SearXNG 引擎补丁已应用（已注释 annas archive / ahmia / ask）"
}

# =============================================================================
# 10. 生成资源限制覆盖配置（docker-compose.override.yml）
# 说明：Docker Compose 会自动合并此文件与官方 docker-compose.yml
#       为各服务添加资源限制、健康检查、日志轮转、安全配置
# =============================================================================
generate_resource_override() {
    log_step "生成资源限制配置（docker-compose.override.yml）"

    local override_file="${LOBEHUB_DIR}/docker-compose.override.yml"

    cat > "${override_file}" << 'OVERRIDEEOF'
# =============================================================================
# LobeHub 资源限制覆盖配置 - 由部署脚本自动生成
# Docker Compose 会自动合并此文件与 docker-compose.yml
# =============================================================================

services:
  lobe:
    deploy:
      resources:
        limits:
          cpus: '__LOBE_CPUS__'
          memory: __LOBE_MEM_LIMIT__m
        reservations:
          cpus: '__LOBE_RESERVE_CPUS__'
          memory: __LOBE_MEM_MB__m
    healthcheck:
      test: ["CMD-SHELL", "node -e \"fetch('http://localhost:3210/api/health').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))\" 2>/dev/null || exit 1"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 90s
    logging:
      driver: json-file
      options:
        max-size: "100m"
        max-file: "3"
    security_opt:
      - no-new-privileges:true

  postgresql:
    deploy:
      resources:
        limits:
          cpus: '__PG_CPUS__'
          memory: __PG_MEM_LIMIT__m
        reservations:
          cpus: '__PG_RESERVE_CPUS__'
          memory: __PG_MEM_MB__m
    logging:
      driver: json-file
      options:
        max-size: "50m"
        max-file: "3"

  redis:
    deploy:
      resources:
        limits:
          cpus: '__REDIS_CPUS__'
          memory: __REDIS_MEM_LIMIT__m
        reservations:
          cpus: '__REDIS_RESERVE_CPUS__'
          memory: __REDIS_MEM_MB__m
    logging:
      driver: json-file
      options:
        max-size: "50m"
        max-file: "3"

  rustfs:
    deploy:
      resources:
        limits:
          cpus: '__RUSTFS_CPUS__'
          memory: __RUSTFS_MEM_LIMIT__m
        reservations:
          cpus: '__RUSTFS_RESERVE_CPUS__'
          memory: __RUSTFS_MEM_MB__m
    logging:
      driver: json-file
      options:
        max-size: "50m"
        max-file: "3"

  searxng:
    deploy:
      resources:
        limits:
          cpus: '__SEARXNG_CPUS__'
          memory: __SEARXNG_MEM_LIMIT__m
        reservations:
          cpus: '__SEARXNG_RESERVE_CPUS__'
          memory: __SEARXNG_MEM_MB__m
    logging:
      driver: json-file
      options:
        max-size: "50m"
        max-file: "3"

OVERRIDEEOF

    # 替换占位符（资源限制值由 detect_host_resources 计算）
    sed -i \
        -e "s|__LOBE_CPUS__|${LOBE_CPUS}|g" \
        -e "s|__LOBE_MEM_LIMIT__|${LOBE_MEM_LIMIT}|g" \
        -e "s|__LOBE_RESERVE_CPUS__|${LOBE_RESERVE_CPUS}|g" \
        -e "s|__LOBE_MEM_MB__|${LOBE_MEM_MB}|g" \
        -e "s|__PG_CPUS__|${PG_CPUS}|g" \
        -e "s|__PG_MEM_LIMIT__|${PG_MEM_LIMIT}|g" \
        -e "s|__PG_RESERVE_CPUS__|${PG_RESERVE_CPUS}|g" \
        -e "s|__PG_MEM_MB__|${PG_MEM_MB}|g" \
        -e "s|__REDIS_CPUS__|${REDIS_CPUS}|g" \
        -e "s|__REDIS_MEM_LIMIT__|${REDIS_MEM_LIMIT}|g" \
        -e "s|__REDIS_RESERVE_CPUS__|${REDIS_RESERVE_CPUS}|g" \
        -e "s|__REDIS_MEM_MB__|${REDIS_MEM_MB}|g" \
        -e "s|__RUSTFS_CPUS__|${RUSTFS_CPUS}|g" \
        -e "s|__RUSTFS_MEM_LIMIT__|${RUSTFS_MEM_LIMIT}|g" \
        -e "s|__RUSTFS_RESERVE_CPUS__|${RUSTFS_RESERVE_CPUS}|g" \
        -e "s|__RUSTFS_MEM_MB__|${RUSTFS_MEM_MB}|g" \
        -e "s|__SEARXNG_CPUS__|${SEARXNG_CPUS}|g" \
        -e "s|__SEARXNG_MEM_LIMIT__|${SEARXNG_MEM_LIMIT}|g" \
        -e "s|__SEARXNG_RESERVE_CPUS__|${SEARXNG_RESERVE_CPUS}|g" \
        -e "s|__SEARXNG_MEM_MB__|${SEARXNG_MEM_MB}|g" \
        "${override_file}"

    log_success "docker-compose.override.yml 已生成: ${override_file}"
}

# =============================================================================
# 11. 部署 LobeHub
# =============================================================================
deploy_lobehub() {
    log_step "部署 LobeHub 服务"

    # 显示资源分配摘要
    log_info "资源分配摘要（模式: ${LOBEHUB_RESOURCE_MODE:-shared}）："
    log_info "  宿主 CPU: ${CPU_CORES} 核, 内存: ${TOTAL_MEM_MB} MB"
    log_info "  lobe       主应用: CPU=${LOBE_CPUS}核, 内存=${LOBE_MEM_MB}MB"
    log_info "  postgresql 数据库: CPU=${PG_CPUS}核, 内存=${PG_MEM_MB}MB"
    log_info "  redis      缓存:   CPU=${REDIS_CPUS}核, 内存=${REDIS_MEM_MB}MB"
    log_info "  rustfs     S3存储: CPU=${RUSTFS_CPUS}核, 内存=${RUSTFS_MEM_MB}MB"
    log_info "  searxng    搜索:   CPU=${SEARXNG_CPUS}核, 内存=${SEARXNG_MEM_MB}MB"

    # 1. 运行官方安装脚本（生成 docker-compose.yml + .env + 初始化数据库）
    #    内部会做公网 IP 探测与 .env 内网地址校验，失败时直接中断部署
    run_official_setup

    # 1.1 应用环境变量覆盖（LOBEHUB_PORT / LOBEHUB_VERSION / DOMESTIC_MIRROR）
    if [[ -n "${LOBEHUB_PORT}" ]]; then
        log_info "覆盖端口为 ${LOBEHUB_PORT}"
        if [[ -f "${LOBEHUB_DIR}/.env" ]]; then
            sed -i "s/^LOBE_PORT=.*/LOBE_PORT=${LOBEHUB_PORT}/" "${LOBEHUB_DIR}/.env"
        fi
        if [[ -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
            sed -i "s/3210:3210/${LOBEHUB_PORT}:${LOBEHUB_PORT}/g" "${LOBEHUB_DIR}/docker-compose.yml"
        fi
    fi
    if [[ -n "${LOBEHUB_VERSION}" ]]; then
        log_info "覆盖 LobeHub 版本为 ${LOBEHUB_VERSION}"
        if [[ -f "${LOBEHUB_DIR}/.env" ]]; then
            sed -i "s|^IMAGE=.*lobehub/lobehub.*|IMAGE=lobehub/lobehub:${LOBEHUB_VERSION}|" "${LOBEHUB_DIR}/.env"
        if ! grep -q "lobehub/lobehub:${LOBEHUB_VERSION}" "${LOBEHUB_DIR}/.env" 2>/dev/null; then
            log_warn "LOBEHUB_VERSION 覆盖未生效，请手动检查 .env 中 IMAGE 行"
        fi
        fi
    fi
    if [[ "${DOMESTIC_MIRROR}" == "false" ]]; then
        log_info "禁用国内镜像，使用 Docker Hub 官方源"
        if [[ -f "${LOBEHUB_DIR}/.env" ]]; then
            sed -i 's|m.daocloud.io|docker.io|g' "${LOBEHUB_DIR}/.env"
            sed -i 's|swr.cn-north-4.myhuaweicloud.com|docker.io|g' "${LOBEHUB_DIR}/.env"
        fi
    fi

    # 2. 修补 SearXNG 引擎配置（注释掉启动会报 ERROR 的引擎）
    patch_searxng_settings

    # 3. 生成资源限制覆盖配置
    generate_resource_override

    # 4. 验证配置
    cd "${LOBEHUB_DIR}"
    if ! docker compose config --quiet 2>&1; then
        log_error "Docker Compose 配置验证失败"
        exit 1
    fi
    log_success "配置验证通过"

    # 5. 拉取镜像（官方脚本可能已拉取部分，确保完整）
    log_info "拉取 Docker 镜像..."
    docker compose pull || {
        log_warn "部分镜像拉取可能失败，尝试继续启动..."
    }

    # 6. 启动服务
    log_info "启动 LobeHub 服务..."
    if docker compose up -d --no-attach searxng; then
        log_success "LobeHub 服务已启动"
    else
        log_error "LobeHub 启动失败，请检查日志"
        docker compose logs --tail=50 2>/dev/null || true
        exit 1
    fi

    # 7. 等待服务就绪
    local check_port
    check_port=$(grep -oP '(?<=^LOBE_PORT=).*' .env 2>/dev/null | tr -d '\r' || echo "")
    check_port="${check_port:-3210}"
    log_info "等待服务就绪 (端口 ${check_port})..."
    local max_wait=300
    local waited=0
    while [[ ${waited} -lt ${max_wait} ]]; do
        if curl -sf "http://localhost:${check_port}/api/health" &> /dev/null; then
            log_success "LobeHub 服务就绪！"
            break
        fi
        sleep 5
        waited=$((waited + 5))
        if (( waited % 30 == 0 )); then
            log_info "  等待中... (${waited}/${max_wait}s)"
        fi
    done

    if [[ ${waited} -ge ${max_wait} ]]; then
        log_warn "服务就绪超时（${max_wait}s）"
        log_info "检查容器状态..."
        docker compose ps 2>/dev/null || true
        log_info "查看日志: docker compose -f ${LOBEHUB_DIR}/docker-compose.yml logs -f"
    fi

    # 7.5 校验首页跳转目标（本地 200 不代表公网可用，必须确认没有被重定向到内网 IP）
    check_redirect_target "${check_port}" || true

    # 8. 显示访问信息
    local host_ip
    host_ip=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "<host-ip>")
    local public_ip=""
    if public_ip=$(detect_public_ip); then
        :
    else
        public_ip=""
    fi
    local rustfs_port
    rustfs_port=$(grep -oP '(?<=^RUSTFS_ADMIN_PORT=).*' .env 2>/dev/null | tr -d '\r' || echo "9001")
    echo ""
    log_success "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    log_success "  LobeHub 部署完成！"
    log_success "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    log_info "  内网访问:        http://${host_ip}:${check_port}"
    if [[ -n "${public_ip}" ]]; then
        log_info "  公网访问:        http://${public_ip}:${check_port}"
    else
        log_warn "  公网访问:        未能探测公网 IP，请从云控制台获取实例公网 IP"
    fi
    log_info "  RustFS 控制台:   http://${host_ip}:${rustfs_port}"
    if [[ -n "${public_ip}" ]]; then
        log_info "  RustFS 公网:     http://${public_ip}:${rustfs_port}"
    fi
    log_info "  部署目录:        ${LOBEHUB_DIR}"
    log_info "  配置文件:        ${LOBEHUB_DIR}/docker-compose.yml"
    log_info "  资源覆盖:        ${LOBEHUB_DIR}/docker-compose.override.yml"
    log_info "  环境变量:        ${LOBEHUB_DIR}/.env"
    echo ""
    log_warn "  重要提示："
    log_warn "  1. 首次访问需在 LobeHub Web UI Settings 中配置 LLM API Key"
    log_warn "  2. 或在 .env 文件中设置 OPENAI_API_KEY 等环境变量"
    log_warn "  3. RustFS 控制台凭据见 .env 中 RUSTFS_ACCESS_KEY/RUSTFS_SECRET_KEY"
    log_warn "  4. 若公网访问首页被 302 重定向到内网地址，请检查 .env 中 APP_URL 是否为公网 IP"
    if [[ -n "${public_ip}" ]]; then
        log_warn "  5. 如需公网访问，请在云服务器安全组放行端口 ${check_port} 和 ${rustfs_port}"
    fi
    echo ""
}

# =============================================================================
# 12. 停止服务
# =============================================================================
stop_lobehub() {
    log_step "停止 LobeHub 服务"

    if [[ ! -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
        log_error "未找到 docker-compose.yml，请先执行部署"
        exit 1
    fi

    cd "${LOBEHUB_DIR}"
    docker compose down
    log_success "LobeHub 服务已停止"
}

# =============================================================================
# 13. 启动服务（已停止时）
# =============================================================================
start_lobehub() {
    log_step "启动 LobeHub 服务"

    if [[ ! -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
        log_error "未找到 docker-compose.yml，请先执行部署"
        exit 1
    fi

    cd "${LOBEHUB_DIR}"
    docker compose up -d --no-attach searxng
    log_success "LobeHub 服务已启动"
}

# =============================================================================
# 14. 重启服务
# =============================================================================
restart_lobehub() {
    log_step "重启 LobeHub 服务"

    if [[ ! -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
        log_error "未找到 docker-compose.yml，请先执行部署"
        exit 1
    fi

    cd "${LOBEHUB_DIR}"
    docker compose restart
    log_success "LobeHub 服务已重启"
}

# =============================================================================
# 15. 查看服务状态
# =============================================================================
status_lobehub() {
    log_step "查看 LobeHub 服务状态"

    if [[ ! -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
        log_warn "未找到 docker-compose.yml，请先执行部署"
        return 1
    fi

    cd "${LOBEHUB_DIR}"
    docker compose ps

    echo ""
    log_info "资源使用情况："
    docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}" 2>/dev/null || log_warn "容器未运行"
}

# =============================================================================
# 16. 查看日志
# =============================================================================
logs_lobehub() {
    log_step "查看 LobeHub 日志"

    if [[ ! -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
        log_error "未找到 docker-compose.yml，请先执行部署"
        exit 1
    fi

    cd "${LOBEHUB_DIR}"
    local follow_flag=""
    if [[ "${1:-}" == "-f" ]]; then
        follow_flag="-f"
    fi
    docker compose logs ${follow_flag} --tail=100
}

# =============================================================================
# 17. 重新配置（更新资源分配）
# =============================================================================
reconfigure_lobehub() {
    log_step "重新配置 LobeHub"

    log_warn "此操作将重新检测宿主机资源并更新资源限制配置，然后重启服务"
    read -r -p "确认继续？[y/N] " confirm
    if [[ "${confirm}" != "y" && "${confirm}" != "Y" ]]; then
        log_info "已取消"
        return 0
    fi

    detect_host_resources
    generate_resource_override

    if [[ -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
        cd "${LOBEHUB_DIR}"
        docker compose down --remove-orphans 2>/dev/null || true
        sleep 2
        docker compose up -d --no-attach searxng
        log_success "服务已使用新资源配置重启"
    else
        log_warn "未找到现有配置，请先执行 deploy"
    fi

    log_success "重新配置完成"
}

# =============================================================================
# 18. 清理（移除所有容器和数据卷）
# =============================================================================
cleanup_lobehub() {
    log_step "清理 LobeHub 部署"

    log_warn "此操作将停止并移除所有 LobeHub 容器、网络和数据卷"
    read -r -p "确认继续？[y/N] " confirm
    if [[ "${confirm}" != "y" && "${confirm}" != "Y" ]]; then
        log_info "已取消"
        return 0
    fi

    if [[ -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
        cd "${LOBEHUB_DIR}"
        docker compose down -v --remove-orphans 2>/dev/null || true
    fi

    log_info "如需完全删除部署目录，请手动执行："
    log_info "  rm -rf ${LOBEHUB_DIR}"
    log_success "清理完成"
}

# =============================================================================
# 19. 显示帮助信息
# =============================================================================
show_help() {
    cat << 'HELP_EOF'
LobeHub (LobeChat) Docker Compose 生产级部署脚本（国内优化版）

用法: ./lobehub.sh <command> [options]

命令:
  deploy          一键部署 LobeHub（自动安装Docker + 配置国内镜像源 + 运行官方安装脚本）
  stop            停止 LobeHub 服务
  start           启动 LobeHub 服务（已停止时）
  restart         重启 LobeHub 服务
  status          查看服务状态与资源使用
  logs [-f]       查看服务日志（-f 实时跟踪）
  reconfigure     重新检测宿主机资源并更新资源限制
  validate        验证配置文件语法
  install-docker  仅安装/升级 Docker（不部署 LobeHub）
  help            显示此帮助信息

部署架构（服务端数据库模式）:
  - lobe        (主应用)     镜像: lobehub/lobehub          端口: 3210
  - postgresql  (数据库)     镜像: paradedb/paradedb:pg17   端口: 5432
  - redis       (缓存)       镜像: redis:7-alpine            端口: 6379
  - rustfs      (S3存储)     镜像: rustfs/rustfs             端口: 9000/9001
  - searxng     (搜索引擎)   镜像: searxng/searxng           端口: (内部)

部署流程:
  1. 安装/升级 Docker Engine 和 Docker Compose
  2. 配置国内 Docker Hub 镜像加速源
  3. 运行 LobeHub 官方安装脚本 (https://lobe.li/setup.sh)
     - 自动生成 docker-compose.yml, .env, searxng-settings.yml, bucket.config.json
     - 自动生成安全密钥 (AUTH_SECRET, KEY_VAULTS_SECRET, RUSTFS_SECRET_KEY)
     - 自动初始化 PostgreSQL 数据库
  4. 生成 docker-compose.override.yml 添加资源限制
  5. 拉取镜像并启动服务

核心特性:
  - 自动检测并安装/升级 Docker Engine (要求 >= 20.10)
  - 自动安装 Docker Compose v2 插件 (要求 >= 2.0)
  - Docker 安装使用阿里云镜像源
  - Docker Compose 下载使用国内代理
  - 自动配置国内 Docker Hub 镜像加速源
  - 使用 LobeHub 官方安装脚本生成配置
  - 动态资源分配：支持 shared（60%）和 dedicated（90%）两种模式

资源分配策略:
  - shared（默认）: LobeHub 全栈占 60%，系统预留 40%（共驻部署）
  - dedicated      : LobeHub 全栈占 90%，系统预留 10%（专属部署）
  - 各服务按内部比例等比例缩放:
    lobe 60%, postgresql 20%, redis 8%, rustfs 8%, searxng 4%
  - 安全上限: 所有容器内存硬限制之和不得超过物理内存的 90%
    （防止容器内存超限导致宿主机 OOM，超出时自动按比例缩减）

环境变量覆盖:
  LOBEHUB_DEPLOY_MODE     部署模式 (1=端口模式, 2=本地模式, 默认: 1)
  LOBEHUB_PUBLIC_IP       公网 IP (端口模式下自动探测，探测失败或需指定时手动设置)
  LOBEHUB_RESOURCE_MODE   资源模式 (shared=60%, dedicated=90%, 默认: shared)

示例:
  # 一键部署（端口模式，IP访问，默认 shared 60%）
  ./lobehub.sh deploy

  # 指定公网 IP（EIP/NAT 架构或无法自动探测时使用）
  LOBEHUB_PUBLIC_IP=<your-public-ip> ./lobehub.sh deploy

  # 专属部署（LobeHub 占 90% 资源）
  LOBEHUB_RESOURCE_MODE=dedicated ./lobehub.sh deploy

  # 本地测试模式
  LOBEHUB_DEPLOY_MODE=2 ./lobehub.sh deploy

  # 重新检测资源并更新配置
  ./lobehub.sh reconfigure

  # 查看实时日志
  ./lobehub.sh logs -f

  # 仅安装 Docker
  ./lobehub.sh install-docker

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
            deploy_lobehub
            ;;
        install-docker)
            preflight_check
            log_success "Docker 环境准备完成，可执行 ./lobehub.sh deploy 进行部署"
            ;;
        stop)
            stop_lobehub
            ;;
        start)
            start_lobehub
            ;;
        restart)
            restart_lobehub
            ;;
        status)
            status_lobehub
            ;;
        logs)
            logs_lobehub "${2:-}"
            ;;
        reconfigure)
            preflight_check
            reconfigure_lobehub
            ;;
        validate)
            if [[ ! -f "${LOBEHUB_DIR}/docker-compose.yml" ]]; then
                log_error "未找到 docker-compose.yml，请先执行 deploy 或 reconfigure"
                exit 1
            fi
            cd "${LOBEHUB_DIR}"
            docker compose config --quiet && log_success "配置验证通过" || log_error "配置验证失败"
            # 校验 .env 中的 URL 是否误用内网地址（会导致公网访问 302 到不可达 IP）
            verify_env_no_private_ip || true
            # 检查首页响应头中的跳转目标
            check_redirect_target "${LOBEHUB_PORT:-3210}"
            ;;
        cleanup)
            cleanup_lobehub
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
