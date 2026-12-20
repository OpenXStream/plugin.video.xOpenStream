# -*- coding: utf-8 -*-

"""
p = Params()                                            # base_url aus sys.argv[0]
p.load()                                                # params aus sys.argv[2]
print(p.action)                                         # 'list'
print(p['action'])                                      # 'list'

p.dump()                                                # base_url aus sys.argv[0]
p.dump(data={'action': 'list', 'site': 'mySite'})      # base_url aus sys.argv[0]
p.dump('plugin://plugin.video.foo')                     # eigene base_url
p.dump('plugin://plugin.video.foo', {'action': 'list'})
"""

import base64
import json
import sys
import zlib
from urllib.parse import parse_qsl, urlencode, urlparse


class Params(dict):

    def __init__(self, baseUrl=None):
        super(Params, self).__init__()
        self._base_url = baseUrl if baseUrl else sys.argv[0] if len(sys.argv) > 0 else ""

    def __getattr__(self, key):
        # Interne Attribute nicht aus dem Dict holen
        if key.startswith("_"):
            raise AttributeError(key)
        return self.get(key)  # gibt None zurück wenn key nicht existiert

    def __setattr__(self, key, value):
        if key.startswith("_"):
            super(Params, self).__setattr__(key, value)
        else:
            self[key] = value

    def __delattr__(self, key):
        if key.startswith("_"):
            super(Params, self).__delattr__(key)
        else:
            self.pop(key, None)

    def load(self, url=None):
        if url is None:
            query = sys.argv[2].lstrip("?") if len(sys.argv) > 2 else ""
        else:
            query = urlparse(url).query

        for key, value in parse_qsl(query):
            self[key] = value

        return self

    def dump(self, data=None, base_url=None):
        url = base_url if base_url is not None else self._base_url
        params = data if data is not None else self
        if not params:
            return url
        return "%s?%s" % (url, urlencode(params))

    def to_json(self):
        """Serialize the Params object to a JSON formatted str."""
        return json.dumps(self, ensure_ascii=False)

    def from_json(self, json_str):
        """Deserialize a JSON formatted str to a Params object."""
        data = json.loads(json_str)
        self.update(data)
        return self

    def to_base64(self):
        """Serialize the Params object to a URL-safe Base64 encoded str."""
        json_str = self.to_json()
        compressed = zlib.compress(json_str.encode('utf-8'))
        b64_encoded = base64.urlsafe_b64encode(compressed)
        return b64_encoded.decode('ascii').rstrip('=')

    def from_base64(self, b64_str):
        """Deserialize a URL-safe Base64 encoded str into this Params object."""
        payload = str(b64_str).strip()
        payload += '=' * (-len(payload) % 4)
        compressed = base64.b64decode(payload.encode('ascii'), altchars=b'-_', validate=True)
        json_str = zlib.decompress(compressed).decode('utf-8')
        data = json.loads(json_str)
        if not isinstance(data, dict):
            raise ValueError("Payload must contain a JSON object")
        self.clear()
        self.update(data)
        return self

    def toPayload(self):
        """Serialize this object to a compressed, URL-safe Base64 string."""
        return self.to_base64()

    def fromPayload(self, payload):
        """Deserialize a payload string into this Params object."""
        return self.from_base64(payload)

    # Compatibility aliases
    def to_playload(self):
        return self.toPayload()

    def from_playload(self, playload_str):
        return self.fromPayload(playload_str)
