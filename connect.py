#!/usr/bin/env python3
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile

ORDER = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
PRIVATE = bytes.fromhex('3041020100301306072a8648ce3d020106082a8648ce3d030107042730250201010420')
PUBLIC = bytes.fromhex('3059301306072a8648ce3d020106082a8648ce3d030107034200')
NOTE = re.compile(r'hub1\.([A-Za-z0-9_-]{87})\.([A-Za-z0-9_-]{80,6000})')
TRUSTED = ('OWNER', 'COLLABORATOR', 'MEMBER')


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip('=')


def unb64(text):
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def openssl(data, *args):
    return subprocess.run(['openssl', *args], input=data, capture_output=True, check=True).stdout


def pair(secret):
    seed = int.from_bytes(hmac.new(secret.encode(), b'connect', hashlib.sha512).digest(), 'big')
    private = PRIVATE + (seed % (ORDER - 1) + 1).to_bytes(32, 'big')
    return private, openssl(private, 'pkey', '-inform', 'DER', '-pubout', '-outform', 'DER')[-65:]


def read(secret, text, unlock):
    found = NOTE.search(text or '')
    if not found:
        raise ValueError("There was no sign-in in that note.")
    private, public = pair(secret)
    theirs, body = (unb64(x) for x in found.groups())
    with tempfile.NamedTemporaryFile() as f:
        f.write(PUBLIC + theirs)
        f.flush()
        try:
            common = openssl(private, 'pkeyutl', '-derive', '-keyform', 'DER', '-inkey', '/dev/stdin', '-peerform', 'DER', '-peerkey', f.name)
        except subprocess.CalledProcessError:
            common = b''
    raw = unlock(hmac.new(common, b'hub1' + theirs + public, hashlib.sha256).hexdigest(), body) if common else None
    if raw is None:
        raise ValueError("The recorder couldn't open that sign-in. Its lock may have changed since the page was opened.")
    got = json.loads(raw)
    if got.get('platform') != 'instagram' or not re.fullmatch(r'\d{5,30}', str(got.get('id'))) or not re.fullmatch(r'[\w.-]{20,2000}', str(got.get('token'))):
        raise ValueError("That sign-in is missing something.")
    return {'platform': 'instagram', 'handle': str(got.get('handle')).lower(), 'id': str(got['id']), 'token': got['token'], 'by': 'page'}


def main():
    import social
    page = os.environ.get('PAGE_URL', '').rstrip('/')
    try:
        names = {social.handle(b.get('instagram')) for b in social.load('brands.json').get('brands') or []}
        tok = read(os.environ.get('HUB_TOKENS', '').strip(), os.environ.get('BODY', ''), social.unlock)
        if tok['handle'] not in names:
            raise ValueError(f"@{tok['handle']} isn't one of the accounts in brands.json.")
        me = social.look(tok)
        print(f"Connected @{tok['handle']}: {me.get('media_count', 0)} posts, {me.get('followers_count', 0)} followers.\n\n[Money Hub]({page}/hub.html) updates it by itself every 10 minutes from now on. The first numbers show up in a few minutes. You can close this tab.")
        done = 'completed'
    except Exception as e:
        why = social.clean(e) if isinstance(e, (social.ApiError, ValueError)) else 'Something broke while checking it (' + type(e).__name__ + ').'
        if isinstance(e, social.ApiError) and (e.retry or e.limit):
            print(f"Instagram isn't answering right now, so this isn't checked yet. The recorder tries again by itself every 10 minutes. You don't need to do anything.\n\nIt said: {why}")
            done = 'later'
        else:
            print(f"That didn't connect. {why}\n\nOpen [Connect Instagram]({page}/connect.html) and press the button again.")
            done = 'not_planned'
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            f.write(f'done={done}\n')


if __name__ == '__main__':
    sys.exit(main())
