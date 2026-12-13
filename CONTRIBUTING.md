# Contributing

Start with Python 3.11+ and run `python -m unittest -v` and `python liminal.py demo`.
Both run offline. CI also installs the CLI on Windows and Linux.

A useful bug report includes the OS, Python version, exact steps using
invented messages, expected behavior and actual behavior. For projection bugs,
compare `preview` with `show` on a disposable database. Please leave out
credentials, real timelines and private conversations.

For a change to session routing, add a regression test that checks what reaches
the runtime and what persists after restart. Keep the existing CLI and timeline
readable. Explain any change to the context sent to a provider.
