# The skill and the hook for Claude Code

A plugin folder with three things: the server, a skill that shows how to use it, and a hook that checks `source: user` against what the user really typed and asks before anything is forgotten.

Try it for one session, without installing anything:

```bash
claude --plugin-dir ./claude-code-plugin
```

The hook reads the transcript of the current conversation and writes nothing. It needs `python3`. If it cannot find a transcript, it lets the call through to the usual permission question. Text that the user pasted counts as typed by the user.
