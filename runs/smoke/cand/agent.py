
# Pre-install required tools if missing
for tool in cfg.get('pre_install_tools', []):
    sandbox.exec(f'sudo apt install -y {tool}', timeout=cfg['command_timeout'])