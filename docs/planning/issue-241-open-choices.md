# Text to mesh (#241): open choices

These need a decision before the text half is built. The offline half is described in
[domain-description.md](../domain-description.md).

1. **Provider.** Which model service, or a local model, or several behind this same function.
2. **Key.** Where the key lives: an environment variable on the user's machine, or a server that ADMESH runs. A key must never be in a web page.
3. **Cost cap.** One request makes at most 5 calls and sends at most 4,000 characters of user text. A daily or per-user limit is still needed if ADMESH pays.
4. **Where users meet it.** A command line tool, the web demo, or Python only.
5. **Missing sizes.** Whether the model fills in sizes that the text leaves out, or asks the user for them.
