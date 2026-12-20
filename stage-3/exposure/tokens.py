"""Tokens are kept only as digests, in memory, on disk and in exports."""

import hashlib


def digest(token):
    return hashlib.sha256(token.encode("utf-8", "surrogateescape")).hexdigest()
