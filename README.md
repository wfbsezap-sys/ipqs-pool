# IPQS Pool

A lightweight API key pool/proxy for [IPQualityScore](https://www.ipqualityscore.com/). Multiple API keys, round-robin rotation, same API interface as the official one.

## Why?

IPQS free tier gives you 5,000 lookups/month per account. With multiple keys, you multiply that limit. This proxy sits in front, rotates keys automatically, and exposes the exact same API.

## Features

- 🔑 **Multi-key round-robin** — add as many IPQS keys as you want
- 🔌 **Drop-in compatible** — same API paths as official IPQS
- 🌐 **Auto-detect client IP** — call `/api/json/ip` without specifying an IP
- 📊 **Stats endpoint** — monitor key usage at `/pool/stats`
- 🔄 **Hot reload** — update keys without restarting via `/pool/reload`
- 🔒 **Optional auth** — protect your pool with a Bearer token
- 🪶 **Zero dependencies** — pure Python 3 stdlib, no pip install needed

## Quick Start

```bash
# 1. Configure
cp config.example.json config.json
# Edit config.json, add your IPQS API keys

# 2. Run
python3 server.py
```

## Configuration

`config.json`:

```json
{
  "keys": [
    "your-ipqs-key-1",
    "your-ipqs-key-2",
    "your-ipqs-key-3"
  ],
  "auth_token": "your-secret-token",
  "port": 8066
}
```

- `keys` — Array of IPQS API keys (get free keys at [ipqualityscore.com](https://www.ipqualityscore.com/create-account))
- `auth_token` — Optional. If set, all requests must include `Authorization: Bearer <token>`
- `port` — Listen port (default: 8066)

## API Usage

### Check a specific IP

```bash
curl "http://localhost:8066/api/json/ip/8.8.8.8" \
  -H "Authorization: Bearer your-secret-token"
```

### Auto-detect caller's IP

```bash
curl "http://localhost:8066/api/json/ip" \
  -H "Authorization: Bearer your-secret-token"
```

### Compatible with official format (key is ignored)

```bash
curl "http://localhost:8066/api/json/ip/any-key-here/8.8.8.8" \
  -H "Authorization: Bearer your-secret-token"
```

### Other endpoints

```bash
# Email validation
curl "http://localhost:8066/api/json/email/test@example.com"

# Phone validation
curl "http://localhost:8066/api/json/phone/+1234567890"

# URL check
curl "http://localhost:8066/api/json/url/https://example.com"
```

### Pool management

```bash
# View key usage stats
curl "http://localhost:8066/pool/stats" -H "Authorization: Bearer your-secret-token"

# Hot reload config (after editing config.json)
curl "http://localhost:8066/pool/reload" -H "Authorization: Bearer your-secret-token"
```

## Deploy as systemd service

```ini
[Unit]
Description=IPQS API Key Pool
After=network.target

[Service]
Type=simple
WorkingDirectory=/path/to/ipqs-pool
ExecStart=/usr/bin/python3 server.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

## Response Format

Responses are identical to the [official IPQS API](https://www.ipqualityscore.com/documentation/proxy-detection-api/overview), with one extra header:

- `X-Pool-Key` — shows which key (truncated) served the request

## Free Tier Limits

Each IPQS free account gets **5,000 lookups/month**. With 10 keys, that's 50,000 lookups/month — for free.

## License

MIT
