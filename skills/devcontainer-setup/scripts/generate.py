#!/usr/bin/env python3
"""Generate a new devcontainer without executing tools, hooks, or project code."""
import argparse
import json
import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / 'assets' / 'template'
LANGUAGES = ('python', 'node', 'rust', 'go')
MARKERS = {
    'python': ('pyproject.toml', 'requirements.txt', 'setup.py'),
    'node': ('package.json', 'tsconfig.json'),
    'rust': ('Cargo.toml',),
    'go': ('go.mod', 'go.sum'),
}
DEFAULTS = {'python': '3.13', 'node': '22', 'rust': 'stable', 'go': '1.24'}
EXTENSIONS = {
    'python': ['ms-python.python', 'ms-python.vscode-pylance', 'charliermarsh.ruff'],
    'node': ['dbaeumer.vscode-eslint', 'esbenp.prettier-vscode'],
    'rust': ['rust-lang.rust-analyzer', 'tamasfe.even-better-toml'],
    'go': ['golang.go'],
}


def generate(project: Path, name=None, languages=None, versions=None):
    project = project.resolve(strict=True)
    if not project.is_dir():
        raise ValueError('Project must be an existing directory')
    if any(character in str(project) for character in ',\n\r'):
        raise ValueError('Project path contains unsupported mount delimiters')
    selected = set(languages) if languages is not None else {
        language for language, markers in MARKERS.items()
        if any((project / marker).is_file() for marker in markers)
    }
    if languages is None and any(project.glob('*.py')):
        selected.add('python')
    if selected - set(LANGUAGES):
        raise ValueError('Unsupported language')
    version = DEFAULTS | (versions or {})
    for language, value in version.items():
        if language not in LANGUAGES or not isinstance(value, str) or not (
            re.fullmatch(r'[0-9]+(?:\.[0-9]+){0,2}', value)
            or (language == 'rust' and value == 'stable')
        ):
            raise ValueError(f'Invalid {language} version')
    display_name = name if name is not None else project.name
    if not isinstance(display_name, str) or not display_name.strip():
        raise ValueError('Project name must be nonempty')
    config = {
        'name': display_name,
        'build': {'dockerfile': 'Dockerfile', 'context': '.'},
        'containerUser': 'vscode', 'remoteUser': 'vscode',
        'updateRemoteUserUID': True, 'init': True,
        'runArgs': ['--cap-drop=ALL', '--security-opt=no-new-privileges:true'],
        'workspaceMount': 'source=${localWorkspaceFolder},target=/workspace,type=bind',
        'workspaceFolder': '/workspace',
        'mounts': ['source=${localWorkspaceFolder}/.devcontainer,target=/workspace/.devcontainer,type=bind,readonly'],
        'containerEnv': {'UV_LINK_MODE': 'copy', 'NPM_CONFIG_IGNORE_SCRIPTS': 'true'},
        'postCreateCommand': ['python3', '/opt/post_install.py'],
    }
    features = {
        f'ghcr.io/devcontainers/features/{language}:1': {'version': version[language]}
        for language in ('node', 'rust', 'go') if language in selected
    }
    if features:
        config['features'] = features
    # Extensions are suggested in documentation, not auto-installed.
    recommendations = [extension for language in LANGUAGES if language in selected
                       for extension in EXTENSIONS[language]]
    dockerfile = (TEMPLATE / 'Dockerfile').read_text(encoding='utf-8')
    python_line = f'RUN uv python install {version["python"]} --default' if 'python' in selected else ''
    dockerfile = dockerfile.replace('# PYTHON_RUNTIME', python_line)
    files = {path.name: path.read_text(encoding='utf-8') for path in TEMPLATE.iterdir() if path.is_file()}
    files['Dockerfile'] = dockerfile
    files['devcontainer.json'] = json.dumps(config, indent=2) + '\n'
    files['DEVCONTAINER-NOTICE.md'] += '\nSelected languages: ' + (', '.join(sorted(selected)) or 'none') + '.\n'
    files['DEVCONTAINER-NOTICE.md'] += '\nOptional editor extensions (review before installing): ' + (', '.join(recommendations) or 'none') + '.\n'
    destination = project / '.devcontainer'
    # mkdir without exist_ok rejects existing directories, files, and dangling links.
    # Build every payload before this point; use exclusive writes as defense in depth.
    destination.mkdir(mode=0o755)
    for filename, content in files.items():
        with (destination / filename).open('x', encoding='utf-8') as output:
            output.write(content)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('--name')
    parser.add_argument('--language', action='append', choices=LANGUAGES)
    for language in LANGUAGES:
        parser.add_argument(f'--{language}-version', default=DEFAULTS[language])
    args = parser.parse_args()
    versions = {language: getattr(args, f'{language}_version') for language in LANGUAGES}
    try:
        target = generate(args.project, args.name, args.language, versions)
    except (OSError, ValueError) as error:
        parser.exit(1, f'No container started. Generation failed: {error}\n'
                       'Existing files are never overwritten; inspect any partial output before retrying.\n')
    print(f'Created {target}. Review files before building; no container was started.')


if __name__ == '__main__':
    main()
