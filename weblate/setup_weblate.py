#!/usr/bin/env python3
"""
Create the Weblate project and one component per script (NEKO, KAERU) through Weblate's REST API.

  dry run (default, prints what would be sent):
      python weblate/setup_weblate.py --url https://weblate.example.org
  really create:
      WEBLATE_TOKEN=wlu_xxx python weblate/setup_weblate.py --url https://weblate.example.org --apply

The token is a personal API key from  Weblate > your profile > API access  (user needs permission to add projects).
Push the files in translation/ to the git repository BEFORE running this, Weblate clones the repository.
"""
import argparse, json, os, sys, urllib.request, urllib.error

REPO = 'https://github.com/pumpkinhasapatch/dokodemo-psp-english.git'
PROJECT = 'dokodemo-psp-english'

# Translators must keep the game's control codes: Weblate's "placeholders" check compares them with the source.
# ksc-bytes enables weblate/ksc_bytes_check.py (self-hosted only; harmless to leave if the check is not installed).
FLAGS = ('placeholders:r"\\[(WORD|VAR)[0-9]+\\]":"[WORDNYA]":"[NYA]":"[KERO]":"[LR]":r"\\[TIC[0-9A-Fa-f]{2}\\]":"<16>":"<04>",'
         'ksc-bytes')

COMPONENTS = [('neko', 'NEKO script'), ('kaeru', 'KAERU script'), ('usagi', 'USAGI script'), ('robo', 'ROBO script'), ('inu', 'INU script')]


def call(base, token, method, path, payload, apply):
    url = base.rstrip('/') + path
    print(f'{method} {url}\n  {json.dumps(payload, ensure_ascii=False)}')
    if not apply:
        return {}
    req = urllib.request.Request(url, json.dumps(payload).encode(), method=method, headers={
        'Authorization': f'Token {token}', 'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {'_error': e.code, '_body': e.read().decode(errors='replace')}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--url', required=True, help='Weblate base URL, e.g. https://weblate.example.org')
    ap.add_argument('--repo', default=REPO)
    ap.add_argument('--branch', default='main')
    ap.add_argument('--project', default=PROJECT)
    ap.add_argument('--access', choices=['public', 'protected', 'private', 'custom'],
                    help='project access control (needs a superuser unless your plan allows it); default = server default')
    ap.add_argument('--apply', action='store_true', help='actually send the requests (default is a dry run)')
    a = ap.parse_args()
    token = os.environ.get('WEBLATE_TOKEN', '')
    if a.apply and not token:
        sys.exit('set WEBLATE_TOKEN first')
    api = a.url.rstrip('/') + '/api'

    proj = {'name': 'Dokodemo PSP English', 'slug': a.project}
    if a.access: proj['access_control'] = a.access
    r = call(api, token, 'POST', '/projects/', proj, a.apply)
    if '_error' in r: print('  ->', r['_error'], r['_body'][:300], '(continuing; project may already exist)')

    first = None
    for slug, title in COMPONENTS:
        comp = {
            'name': title, 'slug': slug, 'vcs': 'git', 'branch': a.branch,
            # the second component shares the first one's checkout instead of cloning the repo again
            'repo': a.repo if first is None else f'weblate://{a.project}/{first}',
            'file_format': 'csv',                                  # "CSV file" (header-defined columns)
            'filemask': f'translation/{slug}/*.csv',
            'new_base': f'translation/templates/{slug}.csv',      # template used for new languages
            'new_lang': 'add', 'source_language': 'ja',
            'check_flags': FLAGS,
            'push_on_commit': True, 'commit_pending_age': 24,     # hours
        }
        r = call(api, token, 'POST', f'/projects/{a.project}/components/', comp, a.apply)
        if r.get('_error') == 400 and 'source_language' in r.get('_body', ''):
            comp.pop('source_language')
            print('  server rejected source_language - retrying without it; set Source language = Japanese in the component settings')
            r = call(api, token, 'POST', f'/projects/{a.project}/components/', comp, a.apply)
        if '_error' in r: print('  ->', r['_error'], r['_body'][:400])
        first = first or slug


if __name__ == '__main__':
    main()
