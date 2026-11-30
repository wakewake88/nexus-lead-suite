"""Turn an exported agent-environment bundle into its replay-only variant.

The export serves writes only when REA can link them to a modelled state target.
This API's write routes are custom actions (`/send`, `/pause`, `/resume`), so
the export withholds them. Replay mode serves every recorded tool instead.

Usage:
    python tools/make_agentenv_replay.py [source_bundle] [destination_bundle]
"""

import pathlib
import shutil
import sys


def main() -> int:
    src = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else 'docs/agent-env/nexus-campaign-2')
    dst = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else 'docs/agent-env/nexus-campaign-replay')
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    docker = dst / 'envs/nexus-campaign-env/Dockerfile'
    text = docker.read_text(encoding='utf-8')
    old = 'CMD ["rea","environment-serve","/env/manifest.json","--evidence","/env/evidence.json"]'
    new = 'CMD ["rea","environment-serve","/env/manifest.json","--evidence","/env/evidence.json","--replay-only"]'
    if old in text:
        docker.write_text(text.replace(old, new), encoding='utf-8', newline='\n')
    elif new not in text:
        raise SystemExit(f'CMD not found in {docker}')

    manifest = dst / 'envs/nexus-campaign-env/manifest.json'
    import json
    tools = len(json.loads(manifest.read_text(encoding='utf-8'))['normalized_result']['tools'])

    verify = dst / 'artifacts/check_nexus-campaign-env/verify.py'
    vtext = verify.read_text(encoding='utf-8')
    vtext = vtext.replace('TOOL_COUNT = 4', f'TOOL_COUNT = {tools}')
    verify.write_text(vtext, encoding='utf-8', newline='\n')

    readme = dst / 'README.md'
    rtext = readme.read_text(encoding='utf-8')
    rtext = rtext.replace('- Tools: 4', f'- Tools: {tools} (replay-only)')
    rtext = rtext.replace(
        '- State: `ev_b7a003b2b2b1889562a3f34f5e5532850c74b73fbbb09bf8207efd1a5f8aa4f5`, derived from the capture',
        '- State: not derived at startup (`--replay-only`)')
    readme.write_text(rtext, encoding='utf-8', newline='\n')
    print(f'replay bundle ready: {dst} ({tools} tools)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
