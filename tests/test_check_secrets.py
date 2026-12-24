import pytest
from check_secrets import find


@pytest.mark.parametrize("text", [
    "-----BEGIN " + "RSA PRIVATE KEY-----",
    "token = 'ghp_" + "a1B2" * 9 + "'",
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "AVYUKT_ADMIN_TOKEN=" + "k3J9xQ2mZ7pL5vR8tW1y",
    "url = 'http://user:" + "hunter22@192.0.2.1/video'",
])
def test_secrets_are_found_but_not_repeated(text):
    [(line, kind)] = find("first\n" + text)
    assert line == 2
    assert text not in kind


@pytest.mark.parametrize("text", [
    "AVYUKT_NODE_KEY=replace-with-random-node-key-min-16-chars",
    '$env:AVYUKT_ADMIN_TOKEN = "<your-admin-token-min-16-chars>"',
    "http://192.0.2.10:8080/video", "AVYUKT_NODE_KEYS=NODE-01=<key>",
])
def test_placeholders_are_allowed(text):
    assert find(text) == []
