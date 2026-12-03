
#!/usr/bin/env python3
"""Modified grouped DNS lists. HaGeZi: GPL-3.0; Perflyst: MIT.
See SOURCES.md and LICENSES for attribution. Python 3.9+.
"""

import re
import urllib.request
from pathlib import Path
import os
import tempfile

HERE = Path(__file__).resolve().parent

BASE = 'https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/'

SOURCES = {
    'fakeshops': [BASE + 'fake-onlydomains.txt'],
    'malware': [BASE + 'tif.medium-onlydomains.txt'],
    'nsfw': [BASE + 'nsfw-onlydomains.txt'],
    'firetv': ['https://perflyst.github.io/PiHoleBlocklist/AmazonFireTV.txt'],
    'gambling': [BASE + 'gambling.mini-onlydomains.txt'],
    'ads_tracking': [BASE + 'light-onlydomains.txt'],
    'aggressive2': [BASE + 'ultimate-onlydomains.txt'],
}

SOCIAL = {
    'analytics.facebook.com',
    'pixel.facebook.com',
    'analytics.tiktok.com',
    'analytics.twitter.com',
    'ads-twitter.com',
    'tr.snapchat.com',
    'ct.pinterest.com',
    'analytics.pinterest.com',
    'px.ads.linkedin.com',
}

# Alte aggressive.txt neutralisieren.
# Bestehende URL bleibt weiterhin erreichbar.
LEGACY_AGGRESSIVE = {
    'placeholder.invalid',
}

# Facebook-Kompatibilitaet fuer aggressive2.txt
AGGRESSIVE_EXCEPTIONS = {
    'graph.facebook.com',
    'graph-fallback.facebook.com',
    'b-graph.facebook.com',
    'b-graph-fallback.facebook.com',
    'z-m-graph.facebook.com',
    'web.facebook.com',
    'web-fallback.facebook.com',
    'connect.facebook.com',
    'connect.facebook.net',
    'fbcdn.net',
    'fbsbx.com',
}

DOMAIN = re.compile(
    r'(?i)^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+'
    r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$'
)


def parse(text):
    out = set()

    for line in text.splitlines():
        line = line.strip().lstrip('\ufeff').split('#', 1)[0].strip()

        if line.startswith('||') and line.endswith('^'):
            line = line[2:-1]

        parts = line.split()

        if len(parts) == 2 and parts[0] in (
            '0.0.0.0',
            '127.0.0.1',
            '::'
        ):
            line = parts[1]

        line = line.lower().rstrip('.')

        if (
            DOMAIN.fullmatch(line)
            and not line.rsplit('.', 1)[-1].isdigit()
        ):
            out.add(line)

    return out


def covered(d, rules):
    labels = d.split('.')

    return any(
        '.'.join(labels[i:]) in rules
        for i in range(len(labels) - 1)
    )


def main():
    groups = {}

    # Filterlisten herunterladen
    for name, urls in SOURCES.items():
        domains = set()

        for url in urls:
            print('Lade', name, url, flush=True)

            req = urllib.request.Request(
                url,
                headers={
                    'User-Agent': 'FritzboxFilterBuilder/2.0'
                }
            )

            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read(100 * 1024 * 1024 + 1)

            if len(data) > 100 * 1024 * 1024:
                raise RuntimeError('Datei zu gross')

            parsed = parse(data.decode('utf-8-sig'))

            if len(parsed) < (5 if name == 'firetv' else 50):
                raise RuntimeError(
                    f'{name}: zu wenige Domains'
                )

            domains.update(parsed)

        # Facebook-Ausnahmen nur fuer aggressive2.txt
        if name == 'aggressive2':
            before = len(domains)

            domains = {
                d for d in domains
                if not covered(d, AGGRESSIVE_EXCEPTIONS)
                and not any(
                    e.endswith('.' + d)
                    for e in AGGRESSIVE_EXCEPTIONS
                )
            }

            removed = before - len(domains)

            print(
                f'{name}: {removed:,} '
                'Facebook-Ausnahmen entfernt',
                flush=True
            )

        groups[name] = domains

    # Alte aggressive.txt dauerhaft neutralisieren
    groups['aggressive'] = LEGACY_AGGRESSIVE.copy()

    # Social-Media-Tracking separat blockieren
    groups['social_media'] = SOCIAL.copy()

    # Eigene Blacklist einlesen
    local = HERE / 'eigene_blacklist.txt'

    if local.exists():
        groups['ads_tracking'].update(
            parse(local.read_text(encoding='utf-8'))
        )

    # Globale Allowlist einlesen
    allow = HERE / 'allowlist.txt'

    exceptions = (
        parse(allow.read_text(encoding='utf-8'))
        if allow.exists()
        else set()
    )

    # Uebergeordnete Domains der Allowlist ermitteln
    parents = set()

    for d in exceptions:
        labels = d.split('.')

        parents.update(
            '.'.join(labels[i:])
            for i in range(len(labels) - 1)
        )

    outputs = {}

    # Filterlisten bereinigen
    for name in (
        'fakeshops',
        'malware',
        'nsfw',
        'firetv',
        'gambling',
        'social_media',
        'ads_tracking',
        'aggressive',
        'aggressive2'
    ):

        # Alte aggressive.txt immer mit genau
        # einer bedeutungslosen Domain erstellen.
        if name == 'aggressive':
            rules = LEGACY_AGGRESSIVE.copy()

        else:
            rules = {
                d for d in groups[name]
                if d not in parents
                and not covered(d, exceptions)
            }

        if not rules:
            raise RuntimeError(
                f'{name}: keine Domains nach Bereinigung; Abbruch'
            )

        outputs[name] = '\n'.join(sorted(rules)) + '\n'

        print(
            f'{name}: {len(rules):,} Domains, '
            f'{len(outputs[name].encode("utf-8")):,} Bytes',
            flush=True
        )

    # Filterlisten sicher und atomar speichern
    for name, data in outputs.items():
        fd, tmp = tempfile.mkstemp(dir=HERE)

        try:
            with os.fdopen(
                fd,
                'w',
                encoding='utf-8',
                newline='\n'
            ) as f:
                f.write(data)

            os.replace(tmp, HERE / (name + '.txt'))

        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    print(
        'Alle Filterlisten erfolgreich aktualisiert.',
        flush=True
    )

    print(
        'aggressive.txt: dauerhaft neutralisiert.',
        flush=True
    )

    print(
        'aggressive2.txt: aktive aggressive Filterliste.',
        flush=True
    )


if __name__ == '__main__':
    main()
