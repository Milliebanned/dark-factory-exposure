"""A package is its ecosystem and its name together.

Inside the service it is one string: the bare name in `plain`, `ecosystem:name`
elsewhere. A name never holds a colon, so the two cannot be confused, and everything a
stage-1 service stored reads as `plain` unchanged.
"""


def identity(ecosystem, name):
    return name if ecosystem == "plain" else f"{ecosystem}:{name}"


def split(package):
    """(ecosystem, name), which is also the order deployments list packages in."""
    ecosystem, colon, name = package.partition(":")
    return (ecosystem, name) if colon else ("plain", package)


def fields(package):
    ecosystem, name = split(package)
    return {"ecosystem": ecosystem, "package": name}
