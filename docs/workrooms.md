# Workrooms · 工作室

One local database holds a home conversation and any number of named rooms. A room
preserves its own conversation across processes. Each send includes a fresh view
of the last three **completed** home turns. Home receives only explicit notes.
The room name and the note text are visible at home.

## Try it without an account

Run these commands in a checkout with Python 3.11 or later.

```sh
python liminal.py demo
python -m unittest -v
```

The demo uses simulated replies in memory, even if you specify `--db`.
Compare the two printed JSON projections. The release moved from Friday to Monday.
The room can see both the update and its earlier blue draft. At home, search for
`blue draft` in the second projection. It should be absent. The Monday note appears once.

To install the CLI, run `python -m pip install .` in a virtual environment. It
has no third-party runtime dependencies. From a downloaded wheel, use
`python -m pip install --no-index ./liminal_shell-0.2.0rc1-py3-none-any.whl`.

## Use with Codex

Install the official Codex CLI and log in with `codex login`. Only `send` and
`work` invoke Codex and consume usage. Use synthetic text when trying this out.
The example is PowerShell. In a POSIX shell use `main=$(liminal new)` and
`room=$(liminal fork "$main" release)` for the two assignments.

```powershell
$main = liminal new
liminal send $main "Release is Friday. Reply OK."
$room = liminal fork $main release
liminal send $room "Draft a blue-themed announcement in a single sentence."
liminal send $main "Move the release to Monday. Reply OK."
liminal rooms $main
liminal preview $room
liminal work $main release "Update the draft using the new date."
liminal handoff $room "Announcement updated for Monday."
liminal preview $main
```

Save the home UUID. After restart, use the same database and run
`liminal rooms HOME` to find each room UUID. Repeating `fork HOME NAME` reopens
the same room. The CLI has no global current session. The UUID always selects
the destination. Room names are case-sensitive after trimming, unique per home,
and limited to 80 printable characters. Rooms cannot be nested.

## Integrate with a host

The host can delegate one task via the Python API. Reuse the same home UUID
across calls. Choose a note explicitly after reading the result.

```python
from contextlib import closing
from liminal import Store, codex

def draft(db_path, home_id, task):
    with closing(Store(db_path)) as store:
        return store.work(home_id, "release", task, codex)
```

The returned pair is the room UUID and reply. A host may schedule this call
itself. The CLI does not run a daemon, parse commands from model output, or
automatically forward a reply. Keep the home UUID under host control.

## What crosses the boundary

| Operation | Reads | Writes |
|---|---|---|
| `fork HOME NAME` | Room names for this home | New room metadata only on first open |
| `send ROOM TEXT` | Recent completed home dialogue and room history | Room turn and parent sequence cursor |
| `work HOME NAME TEXT` | Same as opening and sending | Same as opening and sending |
| `handoff ROOM NOTE` | Room and home status | One attributed home event, up to 1,000 characters |
| `send HOME TEXT` | Home dialogue and handoff notes | Home turn |
| `preview ID` | Context for the next send, before adding the new message | No timeline events |
| `show ID` | Stored events including failed attempts | No timeline events |

Only user and assistant dialogue from completed home turns is copied into the
runtime request. No handoff event, failed attempt or pending turn is in this
background. Later home dialogue may itself mention a note. Local history is
replayed in full except preflight failures. The parent cursor is captured under
the same SQLite write lock as the room turn start. A later home update will
appear on the next room send. Handoff cannot mask an unresolved turn. Repeating
the same note for the last completed room turn is a no-op. A different note
requires another completed room turn. Handoff leaves the room available.

The database defaults to `~/.liminal-shell/timeline.sqlite3`. Put
`--db PATH` before the subcommand to choose another. Keep a backup before
trying a new version. Earlier versions ignore note events and lack workroom
semantics. Use a separate database for older clients.

This is single-user context separation. Anyone with database access can read
both timelines. Real sends transmit the projected text to Codex. CLI arguments
may persist in shell history. Keep databases, command history and private
transcripts out of bug reports. No project file synchronization, file writing,
model switching, memory extraction or access-control boundary is provided.
See [turn failure handling](phase-1.md) before attempting recovery.

## 中文快速上手

在仓库目录运行 `python liminal.py demo`，无需登录。演示用模拟回复和内存数据库，
可以对照两段 JSON，看看工作室能看到什么、主线收到什么。
在虚拟环境里运行 `python -m pip install .` 后即可用 `liminal` 命令。
上方 PowerShell 示例里用 `$main` 表示主线，避开了系统自带的 `$HOME` 变量。

- `fork` 按主线和名字新建或找回工作室。记下主线 ID，重启后用 `rooms` 找回房间。
- `send` 发给指定会话。`work` 按名字进工作室并发一条任务。只有这两项会调用 Codex。
- 每次工作室发送时，会重新读取主线最近三轮已完成的双方对话，和工作室自己的历史一起发给模型。
- `handoff` 将房间名和你指定的纸条带回主线。每个已完成的工作室回合可带一张，最多 1,000 个字符。交回后仍可续工。
- `show` 看实际存档，`preview` 看下次发送会带上的内容。登录失败的输入保留在存档里，不进入模型上下文。
- 这版只处理文字。房间共用本机数据库，有数据库访问权的人能读到全部内容。请用合成数据复现问题。
