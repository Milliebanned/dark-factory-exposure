"""Each ecosystem's text and order, as the stage-2 rules state them."""

import unittest

import support  # noqa: F401  (puts the service on the path)

from exposure.versions import parse

CHAINS = {
    "plain": ["0.0.0", "1.9.0", "1.10.0", "2.0.0"],
    "wren": [
        # numeric identifiers are newer than alphanumeric ones; a prefix is older
        "1.0.0-alpha", "1.0.0-alpha.beta", "1.0.0-alpha.1", "1.0.0-beta", "1.0.0-beta.x",
        "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0-2", "1.0.0-11", "1.0.0", "1.0.1-0", "1.0.1",
    ],
    "heron": [
        "1.0.dev0", "1.0a1", "1.0a2", "1.0b1", "1.0rc1", "1.0", "1.0.post1", "1.0.1", "1.1", "2", "1!0.1",
    ],
    "crane": [
        # "~" < end of a run < letters < "." < "+"
        "0~", "0", "0a", "1.0~~", "1.0~", "1.0~rc1", "1.0", "1.0-1", "1.0-1.1", "1.0a~", "1.0a", "1.0aa",
        "1.0.1", "1.0+dfsg", "1.1", "1.10", "2", "1:0.1",
    ],
}
SAME = {
    "wren": [("1.4.0", "1.4.0+exp.7"), ("1.4.0-rc.2", "1.4.0-rc.2+b.007")],
    "heron": [("2.0", "2.0.0"), ("2", "0!2.0.0.0.0"), ("1.0rc1", "1.0.0rc1")],
    "crane": [("1.2", "0:1.2-0"), ("1.02", "1.2"), ("1.0a0", "1.0a")],
}
INVALID = {
    "plain": ["1.0", "1.0.0-rc", "01.0.0", "1.0.0 ", "1.0.1234567890"],
    "wren": ["1.0", "1.0.0-", "1.0.0-01", "1.0.0-a..b", "1.0.0+", "01.0.0", "1.0.0-a_b", "1.0.0-" + "a" * 60],
    "heron": ["v1.0", "1.0.0.0.0.0", "1.0.post", "1.0a1.post1", "1.0-1", "01.0", "1.0.rc1", "!1.0"],
    "crane": ["a1.0", "1.0-", "1:", "01:1.0", "1.0-1-2", "1.1234567890", "1_0", ""],
}


class Versions(unittest.TestCase):
    def test_order(self):
        for ecosystem, chain in CHAINS.items():
            for older, newer in zip(chain, chain[1:]):
                self.assertLess(parse(ecosystem, older), parse(ecosystem, newer), (ecosystem, older, newer))

    def test_same_version_written_differently(self):
        for ecosystem, pairs in SAME.items():
            for left, right in pairs:
                self.assertIsNotNone(parse(ecosystem, left))
                self.assertEqual(parse(ecosystem, left), parse(ecosystem, right), (ecosystem, left, right))

    def test_invalid_text(self):
        for ecosystem, texts in INVALID.items():
            for text in texts:
                self.assertIsNone(parse(ecosystem, text), (ecosystem, text))


if __name__ == "__main__":
    unittest.main()
