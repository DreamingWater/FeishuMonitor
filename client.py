import json, os, subprocess, shutil
from controller import ROOT
CLI = ROOT/'official-cli'/'lark-cli.exe'
if not CLI.exists():
    CLI = shutil.which('lark-cli') or 'lark-cli'
PROFILE = 'feishu-monitor'
REQUIRED = {'im:message:readonly', 'im:message.group_msg:get_as_user', 'im:chat:read'}

def call(cli, args):
    env = dict(os.environ, LARKSUITE_CLI_NO_UPDATE_NOTIFIER='1', LARKSUITE_CLI_NO_SKILLS_NOTIFIER='1')
    result = subprocess.run([str(cli), *args, '--profile', PROFILE], env=env,
                            capture_output=True, encoding='utf-8-sig', timeout=30)
    if result.returncode:
        raise ValueError('Feishu CLI did not complete; no raw output retained.')
    return json.loads(result.stdout)

