"""Publish only the verified project's committed source to the authorized branch."""
import os, re, subprocess, sys
from pathlib import Path

URL = 'https://github.com/Seann2003/GuaranteeAgent.git'
BRANCH = 'agn-build'
PENDING = Path('.agn/PUBLISH_PENDING')
ROOT_ALLOWED = {'AGENTS.md','PRODUCT_PLAN.md','ACCEPTANCE_CRITERIA.md','README_START_HERE.md','START_PROMPT.md','README.md','TASKS.json','PROGRESS.md','run-codex.sh','Makefile','.gitignore','.env.example','.dockerignore','package.json','package-lock.json','pnpm-lock.yaml','pnpm-workspace.yaml','yarn.lock','tsconfig.json','docker-compose.yml','docker-compose.yaml','compose.yml','compose.yaml','pyproject.toml','requirements.txt','uv.lock','foundry.toml','remappings.txt','LICENSE','.npmrc','.nvmrc','.node-version','.python-version','.editorconfig','.prettierrc','.prettierignore','eslint.config.mjs','playwright.config.ts','vitest.config.ts'}
DIRS = {'apps','services','contracts','research','packages','infra','scripts','tests','docs','.github'}
HARNESS = {'.agn/guard.py','.agn/route.py','.agn/publish.py','.agn/review-schema.json'}
SECRET_RE = re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----|github_pat_[A-Za-z0-9_]{35,}|gh[pousr]_[A-Za-z0-9]{30,}|sk-proj-[A-Za-z0-9_-]{25,}|sk-live-[A-Za-z0-9_-]{20,}')

def git(*args, capture=True, check=True):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    result = subprocess.run(['git', *args], env=env, stdout=subprocess.PIPE if capture else None, check=check)
    return result.stdout if capture else result.returncode

def names(*args):
    return {os.fsdecode(x) for x in git(*args).split(b'\0') if x}

def allowed(name):
    return name in ROOT_ALLOWED or name in HARNESS or name.startswith('.agn/prompts/') or name.split('/')[0] in DIRS

def check_remote():
    remotes = git('remote').decode().splitlines()
    if 'origin' not in remotes: git('remote','add','origin',URL)
    push = git('remote','get-url','--push','--all','origin').decode().splitlines()
    fetch = git('remote','get-url','origin').decode().strip()
    allowed_urls = {URL, URL[:-4], 'git@github.com:Seann2003/GuaranteeAgent.git'}
    if len(push) != 1 or push[0] not in allowed_urls or fetch not in allowed_urls:
        raise ValueError('Existing origin does not target the authorized GuaranteeAgent repo. No remote was overwritten.')

def audit_index():
    for name in names('ls-files','-z'):
        basename=Path(name).name.lower()
        if (basename.startswith('.env') and basename!='.env.example') or basename.endswith(('.pem','.key','.p12','.pfx','.sqlite','.sqlite3','.db')) or basename in {'id_rsa','id_ed25519','credentials.json','secrets.json'} or name.startswith('.agn/logs/'):
            raise ValueError(f'Sensitive/local file in Git index: {name}')
        # Do not read local files outside repo or print any secret values.
        if name in {'.agn/publish.py'}: continue  # scanner pattern literals, not credentials
        # Submodule gitlinks have no staged blob; stop rather than guess.
        data=git('show', ':'+name)
        if len(data)>50_000_000: raise ValueError(f'Large staged file needs review: {name}')
        if SECRET_RE.search(data): raise ValueError(f'Possible credential in staged file: {name}')

def publish(resume=False):
    check_remote()
    if resume:
        if git('rev-parse','HEAD').decode().strip()!=PENDING.read_text().strip(): raise ValueError('Verified commit changed; rerun verification rather than publish it')
        if git('status','--porcelain','--untracked-files=all').strip(): raise ValueError('Working tree changed since verified commit')
        audit_index()
    else:
        report=Path('.agn/COMPLETION.md'); dest=Path('docs/AGN_COMPLETION.md')
        if dest.exists() and dest.read_bytes()!=report.read_bytes(): raise ValueError('Existing docs/AGN_COMPLETION.md differs; preserving it')
        dest.parent.mkdir(exist_ok=True); dest.write_bytes(report.read_bytes())
        changed=(names('diff','--name-only','-z')|names('diff','--cached','--name-only','-z')|names('ls-files','--others','--exclude-standard','-z'))
        unexpected=sorted(x for x in changed if not allowed(x))
        if unexpected: raise ValueError('Unexpected changes outside project source: '+', '.join(unexpected))
        git('add','-A','--','.')
        audit_index()
        if git('diff','--cached','--quiet',capture=False,check=False)!=0:
            git('var','GIT_AUTHOR_IDENT'); git('var','GIT_COMMITTER_IDENT')
            git('commit','-m','Build and verify Agent Guarantee Network MVP',capture=False)
        if git('status','--porcelain').strip(): raise ValueError('Unexpected uncommitted files after commit')
        PENDING.write_text(git('rev-parse','HEAD').decode().strip()+'\n')
    commit=git('rev-parse','HEAD').decode().strip()
    # No force, no main branch, no PR, no branch protection bypass.
    git('push','--porcelain','origin',f'HEAD:refs/heads/{BRANCH}',capture=False)
    ref=git('ls-remote','--heads','origin',f'refs/heads/{BRANCH}').decode().split()
    if len(ref)<2 or ref[0]!=commit: raise ValueError('Remote commit could not be verified')
    Path('.agn/PUBLISHED').write_text(f'{commit}\nhttps://github.com/Seann2003/GuaranteeAgent/tree/{BRANCH}\n')
    PENDING.unlink(missing_ok=True)
    print('Published verified commit:', commit)

if __name__=='__main__':
    try:
        if len(sys.argv)>1 and sys.argv[1]=='--check-remote': check_remote()
        else: publish('--resume' in sys.argv)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f'PUBLISH STOPPED: {exc}',file=sys.stderr); sys.exit(1)
