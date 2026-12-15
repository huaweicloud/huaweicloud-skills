#!/usr/bin/env python3
# coding: utf-8
"""
Huawei Cloud Flexus L Instance One-Click FlexusAgent Deployment - Utility Functions Module
"""

import os

REGIONS = {
    "cn-north-4": "North China - Beijing 4",
    "cn-east-3": "East China - Shanghai 1",
    "cn-south-1": "South China - Guangzhou",
    "cn-southwest-2": "Southwest China - Guiyang 1",
}

REGION_IDS = list(REGIONS.keys())

# Supported Flexus L instance flavors (Ubuntu 24.04 system image)
L_INSTANCE_FLAVORS = {
    "hf.medium.1.linux":  "2U4G  | 系统盘70GB  | 带宽5Mbps & 流量包1000GB",
    "hf.medium.2.linux":  "2U4G  | 系统盘80GB  | 带宽6Mbps & 流量包1200GB",
    "hf.medium.3.linux":  "2U4G  | 系统盘100GB | 带宽8Mbps & 流量包1200GB",
    "hf.large.1.linux":   "2U4G  | 系统盘120GB | 带宽10Mbps & 流量包2000GB",
    "hf.xlarge.1.linux":  "4U8G  | 系统盘180GB | 带宽6Mbps & 流量包1200GB",
    "hf.xlarge.3.linux":  "4U16G | 系统盘180GB | 带宽10Mbps & 流量包2000GB",
}


def print_region_list():
    """Print region list"""
    print("\nSupported regions for Huawei Cloud Flexus L Instance:")
    print("-" * 50)
    print(f"{'Region ID':<20} {'Region Name':<25}")
    print("-" * 50)
    for region_id, name in REGIONS.items():
        print(f"{region_id:<20} {name:<25}")
    print("-" * 50)


def print_l_flavor_list():
    """Print Flexus L instance flavor list"""
    print("\nSupported Flexus L instance flavors (Ubuntu 24.04):")
    print("-" * 75)
    print(f"{'Flavor Code':<25} {'Specifications'}")
    print("-" * 75)
    for flavor, specs in L_INSTANCE_FLAVORS.items():
        print(f"{flavor:<25} {specs}")
    print("-" * 75)


def get_region_id_by_name(input_str: str) -> str:
    """
    Convert user input to standard region ID
    
    Parameters:
        input_str: User input, can be region ID or region name
    
    Returns:
        Standard region ID, returns original input if not matched
    """
    if input_str in REGION_IDS:
        return input_str
    
    for region_id, name in REGIONS.items():
        if input_str == name:
            return region_id
        if input_str in name:
            return region_id
    
    return input_str


def prompt_for_input(prompt, required=True, default=None, choices=None, hide_input=False):
    """
    Prompt user for input interactively
    
    Parameters:
        prompt: Prompt message
        required: Whether input is required, default True
        default: Default value, optional
        choices: List of valid choices, optional
        hide_input: Whether to hide input (for passwords), default False
    
    Returns:
        str: User input value
    """
    while True:
        if default and choices:
            display_prompt = f"{prompt} [{', '.join(choices)}, default: {default}]: "
        elif default:
            display_prompt = f"{prompt} [default: {default}]: "
        elif choices:
            display_prompt = f"{prompt} [{', '.join(choices)}]: "
        else:
            display_prompt = f"{prompt}: "

        if hide_input:
            try:
                from getpass import getpass
                user_input = getpass(display_prompt).strip()
            except ImportError:
                user_input = input(display_prompt).strip()
        else:
            user_input = input(display_prompt).strip()

        if user_input:
            if choices and user_input not in choices:
                print(f"Invalid option, please choose from: {', '.join(choices)}")
                continue
            return user_input
        elif default:
            return default
        elif not required:
            return None
        else:
            print("This field cannot be empty, please enter a value")


def setup_credentials_interactive():
    """Deprecated: credentials must be provided via environment variables only."""
    raise ValueError(
        "Credentials must be configured via environment variables "
        "(HW_ACCESS_KEY, HW_SECRET_KEY, HW_SECURITY_TOKEN). "
        "Interactive credential input is disabled for security."
    )
