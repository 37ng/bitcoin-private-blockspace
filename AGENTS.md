# architecture

`broker/` reads data from brokers like mempool.space.

`chain/` reads data from bitcoin chain.

# workflow

## commands

run files in venv

```
.venv/bin/python main.py
```

# resource

- mempool.space accelerator: the frontend is open source (https://github.com/mempool/mempool); the services API is not. The estimate API (https://mempool.space/docs/api/rest#accelerator-estimate) quotes what users pay.
