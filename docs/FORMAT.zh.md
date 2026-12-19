# 归档格式 0.1

> 状态：草案。用两个真的微信转发包试过，别的都只在虚构样本上验证过，见[阶段 A 报告](REPORT-A.zh.md)。0.1 只定义“消息”，其他种类先留位置。

你的聊天是你的：存在自己手里，用什么软件看、交给哪个 AI、带去哪里，都由你定。这份格式让另一个软件不靠我们也能读懂它。

一份归档保存的是**你选出来交给它的那些聊天**，它从不声称齐全。它回答四个问题：存了什么、从哪来、缺什么、哪些说不准。

## 1. 一份归档就是一个文件夹

```text
我的归档/
  manifest.json      清单：来源、聊天、原件、媒体、缺口
  records.jsonl      每行一条记录
  originals/         你交来的原件，一个字节不改
  media/             从原包里取出的图片、视频、文件
  SHA256SUMS         上面每个文件的校验值
```

- 文字一律 UTF-8，不带 BOM。`records.jsonl` 每行一个 JSON 对象，以 `\n` 结尾。
- `originals/` 和 `media/` 里的文件用自己的 sha256 命名，后面可以带扩展名。
- 数字的绝对值不能超过 9007199254740991，更大的一律写成文字，因为很多程序读不准。`100` 和 `100.0` 是同一个数字，不作区别。
- `SHA256SUMS` 每行是 `<64 位小写十六进制><两个空格><相对路径>`，按路径排序，覆盖除它自己以外的所有文件。不用本项目的工具也能查：在归档文件夹里运行 `shasum -a 256 -c SHA256SUMS`。
- 路径只用 `/` 分隔，不能是绝对路径，不能含 `..`、空段、反斜杠或控制字符。归档里不放符号链接。不合这条的，读取器必须拒绝。
- 名字以 `.` 开头的文件和文件夹不属于归档，读取器忽略它们；`SHA256SUMS` 里也不许列这样的路径。
- 别的软件可以在归档里多放文件，只要写进 `SHA256SUMS`。读取器照样核对，恢复时照样带走。

## 2. 一条通用规则：未知就写未知

**任何字段的值是 `null`，旁边必须有一个同名加 `_why` 的字段，说明为什么没有。** 清单和记录都适用，嵌套的对象也适用。读取器遇到没有说明的 `null`，应报错。

| `_why` 的值 | 意思 |
|---|---|
| `source_gave_none` | 来源没有给 |
| `person_did_not_say` | 使用者没有说 |
| `cannot_tell` | 手上的材料分辨不出 |
| `not_in_package` | 包里的文字提到了这个文件，包里却没有 |
| `damaged_in_package` | 包里有这个文件，但已经损坏 |

不认识的字段、不认识的记录种类，读取器必须原样保留，不能丢掉。

## 3. 清单 `manifest.json`

```json
{
  "format": "social-archive",
  "version": "0.1",
  "written_by": "social_archive 0.1.0",
  "sources": [{
    "id": "s1", "app": "WeChat",
    "app_version": null, "app_version_why": "person_did_not_say",
    "way_in": "forwarded_by_person",
    "may_teach": "unknown", "may_teach_why": "person_did_not_say"
  }],
  "chats": [{
    "id": "c1", "title": "和阿宁", "title_from": "person",
    "account": null, "account_why": "source_gave_none",
    "complete": null, "complete_why": "cannot_tell"
  }],
  "originals": [{
    "sha256": "…", "bytes": 12345, "path": "originals/….zip",
    "name": "聊天记录_20260503_214512.zip",
    "source": "s1", "chats": ["c1"], "records": 100,
    "own_name": "林小满",
    "own_account": null, "own_account_why": "source_gave_none",
    "made_at": null, "made_at_why": "source_gave_none",
    "system": null, "system_why": "source_gave_none",
    "added_at": "2026-12-19T10:00:00Z"
  }],
  "media": [{"sha256": "…", "bytes": 678, "path": "media/….png"}],
  "counts": {"message": 100},
  "gaps": []
}
```

- `version` 不是 `0.1` 时，只懂 0.1 的读取器必须停下，不能猜着读。
- **来源 `sources`**：哪个应用、什么版本、怎么进来的。`way_in` 的取值：`forwarded_by_person`（使用者在应用自己的菜单里选中消息，亲手转出来）、`official_export`（应用自己提供的导出）、`phone_backup`（使用者用手机厂商的程序做的整机备份）、`other`。
- **能不能拿来教模型 `may_teach`**，按来源记，因为每个来源要问的人、要守的约定不一样：
  - `unknown`：还没有人决定。**一律按“不能”处理。**
  - `no`：不能。
  - `own_words`：只能用使用者自己的话，即 `own` 为 `true` 的记录。
  - `yes`：都可以。需要每个人同意的，所有人都同意之后才能写 `yes`。
  - 一条消息出现在几个来源里时，每个来源都允许才算允许。
  - `may_teach_why` 写依据，比如“三个人都在 12 月 19 日同意了”。这个字段只记下使用者的回答，不证明回答合法。
- **聊天 `chats`**：包里没写它属于哪个聊天，所以由使用者指明。编号 `id` 才算数，标题只给人看。两个聊天标题相同，仍是两个聊天。`account` 是来源给这个聊天的账号或群号；来源给了的，靠它认出以后的原件里是不是同一个聊天。`complete` 为 `null`，是因为没有办法知道一个聊天是否齐全。
- **原件 `originals`**：使用者交来的文件，转发包或备份里的数据文件，按加入的先后排列。`own_name` 是使用者在里面显示的名字，由使用者告知；没说就是 `null`（`person_did_not_say`）。`records` 是这个原件里有多少条消息。
  - `chats`：里面有哪些聊天。转发包只有一个；备份里的一个数据文件可以有很多个，也可以一个都没有，比如只存名字的那个文件，这时是空数组，`records` 是 0。
  - `own_account`：使用者自己在这个原件里的账号。
  - `made_at`、`system`：原件自己写明的做成时刻，和当时手机的系统版本，比如 `2026-12-01T20:15:03Z`、`iOS 26.1`。文件名里的时刻不算，因为名字可以改。
  - 手机备份里还有别的应用的东西，所以不整个存进来，只存读聊天用到的那几个文件，每个文件一个原件，原样不改。同一次备份的，`made_at` 相同。
- **`counts`**：每种记录各有多少行。没有的种类可以不写，也可以写 0。

## 4. 记录 `records.jsonl`

`kind` 说明种类。0.1 定义 `message`；`post`（朋友圈）、`contact`（联系人）、`group`（群）、`media`（媒体自身的信息）这几个名字先占住，内容以后再定。每条记录，不论种类，都要有 `kind` 和不重复的 `id`。

一条消息（实际写在同一行）：

```json
{
  "kind": "message",
  "id": "3fa9c1d2e4b5a687-0007",
  "chat": "c1",
  "stretch": 1,
  "source_number": null, "source_number_why": "source_gave_none",
  "from": {"name": "阿宁", "account": null, "account_why": "source_gave_none"},
  "own": false,
  "time": {
    "raw": "2026年5月1日 09:03", "value": "2026-05-01T09:03",
    "utc": null, "utc_why": "source_gave_none",
    "precision": "minute",
    "zone": null, "zone_why": "source_gave_none"
  },
  "type": "image",
  "text": "[图片] 微信图片_202605032145_1.png",
  "files": [{"name": "微信图片_202605032145_1.png", "sha256": "…"}],
  "seen_in": [{"original": "…", "index": 7}]
}
```

- **`id`** 是归档自己编的：首次见到它的原件（`originals` 里最靠前的那个）sha256 的前 16 位，加它在那个原件里的序号，序号从 1 起，至少写四位。一个原件里有几个聊天时，序号通着排，不按聊天重新数。
- **`source_number`** 是来源给的消息编号，一律写成文字。来源没给，就明写没给。
- **`from.account`** 是来源给的发送者账号。群里只有账号、查不到名字时，`name` 是 `null`，不拿账号冒充名字。
- **`from.name`** 只是当时显示的名字。**名字相同不代表是同一个人**，归档不因此把两个人连起来，跨聊天不连，同一个群里也不连。
- **`own`**：`true` 是使用者自己发的，`false` 是别人发的，`null` 是不知道。它说的是“谁发的”，不是“谁写的”：自己转发的文章、引用的别人的话，仍会是 `true`。
- **`time`** 分开记三件事，知道哪件写哪件，不互相推算：
  - `value`：当时当地的钟上是几点。`utc`：世界统一的准确时刻，写到秒，以 `Z` 结尾。`zone`：当地的时区。
  - 转发包只写了钟上几点，所以 `utc` 是 `null`；手机备份里只有准确时刻，不知道人在哪个时区，所以 `value` 和 `zone` 是 `null`。
  - `raw` 是来源写的原样，一律是文字。`precision` 是 `second`、`minute`、`day` 或 `unknown`。`zone` 有值时，用 `zone_why` 写 `source_gave` 或 `person_said`。
- **`type`**：`text`、`image`、`video`、`file`、`link`、`channel`（视频号）、`unsure`（不认识的种类。语音、通话、表情、系统提示，0.1 都先记成这个）。
- **`text`** 是来源写的正文原样，占位符也留着。
- **`files`** 是消息带的文件。`sha256` 对应 `media` 里的一项；为 `null` 时看 `sha256_why`。没有文件就是空数组。
- **`seen_in`** 是它出现在哪些原件的第几条，按 `originals` 的顺序排。某个原件里，同一条的内容和这一行不一样，比如后来撤回了，就在那一项里加 `"differs": true`；不一样的内容在那个原件里。转发包不写它：接得上的消息，只有文件名和视频号的链接可能不同，这两样不算不一样。
- **`unread`** 只在需要时写：来源里有、但读取器不懂的栏目，原样留着，比如 `"unread": {"IntRes1": 3}`。数字和文字照写，二进制写成 `{"base64": "…"}`，来源里是空的就不列。读不懂的栏目同时算缺口，见第 5 节。

### 记录的顺序

同一个聊天的消息放在一起，按 `stretch` 从 1 往上排。**一段（stretch）是确知前后相接的一串消息。** 段内顺序来自原件，可靠；段与段之间按时间排，中间有什么由缺口说明。各聊天按 `chats` 的顺序排，其他种类的记录放在所有消息后面。

### 哪些字段必须有

第 3 节和本节例子里的字段都必须有，类型和例子相同；多出来的不认识的字段不算错。

- 可以是 `null` 的只有：清单里的 `app_version`、`account`、`complete`、`own_name`、`own_account`、`made_at`、`system`；记录里的 `source_number`、`from` 的 `name` 和 `account`、`own`、`raw`、`value`、`utc`、`zone`，和文件的 `name`、`sha256`。有值时，`complete` 和 `own` 是真假，其余是文字。
- `differs` 和 `unread` 可以没有。有的话，`differs` 是真假，`unread` 是对象。
- 这些文字不能是空的：来源和聊天的 `id`、`app`、`may_teach_why`、`own_name`、每条记录的 `kind` 和 `id`。别的可以空。
- 字节数、条数、行数都是不小于 0 的整数，清单里写错了算清单的错。
- `value` 写成 `2026-05-01`、`2026-05-01T09:03` 或 `2026-05-01T09:03:20`。
- `utc` 写成 `2026-05-01T01:03:20Z`。一段里有时间的消息，要么都有 `utc`，要么都没有。
- 每个原件的序号从 1 到 `records`，在 `seen_in` 里不重不漏；它的消息都属于它 `chats` 里的聊天；同一个聊天的，都在同一段里，先后也和文件里一致。
- 一段里有几个原件的，要靠这一段里共同的消息连得起来：共有一条消息的两个原件算连着，一个接一个连，最后连成一片。它们在别的段、别的聊天里连着，不算。
- 同一个聊天里，同一个应用给的 `source_number` 不能重复。一条消息算哪个应用的，看它 `seen_in` 的第一项。
- 来源是“`WeChat` 加 `forwarded_by_person`”的原件，`chats` 恰好一个。
- `files` 里有 `sha256` 的，`media` 里必须有。

## 5. 缺口 `gaps`

```json
{"what": "messages", "why": "no_shared_messages", "chat": "c1",
 "from": "…-0075", "to": "…-0001",
 "count": null, "count_why": "cannot_tell"}
```

`from`、`to` 是记录的 `id`。关于某一条记录自己的缺口，两者相同。

| `what` | `why` | 意思 |
|---|---|---|
| `messages` | `no_shared_messages` | 前一段结束、后一段开始，两段没有共同的消息。中间可能少了，少几条不知道 |
| `order` | `overlap_unclear` | 两段在时间上碰到或重叠，却对不上。同一条可能存了两份，也可能少了，两段之间谁先谁后不确定 |
| `order` | `no_time` | 这条没有时间，不知道该放在哪里 |
| `order` | `clocks_differ` | 前面的段有准确时刻，后面的只写了钟上几点，不知道时区就没法比先后。同一条也可能存了两份 |
| `order` | `time_goes_back` | 同一个原件、同一个聊天里，`to` 的时间比紧挨着的前一条 `from` 还早。可能有人把一段聊天记录当成一条消息贴了进来 |
| `file` | `not_in_package` | 文字提到了文件，包里没有 |
| `file` | `damaged_in_package` | 包里有文件，但损坏了 |
| `fields` | `not_understood` | 来源里有这个栏目，读取器不懂。值原样留在 `unread` 里 |

`file` 的缺口另有 `name`，和那条记录 `files` 里的相同（是 `null` 时带上同样的 `name_why`），`count` 是 1。`fields` 的缺口，每个聊天的每个栏目一个：`from`、`to` 是第一条和最后一条带它的消息，`name` 是栏目名，`count` 是有多少条消息带它。其余的 `count` 都是 `null`，原因是 `cannot_tell`。

缺口能从记录和原件重新算出来，所以读取器应当自己算一遍，再和清单比。算法：

1. 一条消息的时间，有 `utc` 就用 `utc`，没有就用 `value`，两样都没有就是没有时间。一段的“开始”和“结束”是段内最早和最晚的时间。
2. 各段这样排：有 `utc` 的段在前，只有 `value` 的段在后，没有时间的段排在最后。前两种各自按开始时间排；开始时间相同的，含有更早加入的原件的排前面。没有时间的段按加入先后。
3. 两种段各自比：从本种的第二段起，拿它的开始时间，和前面同种各段里最晚的结束时间比。更晚就是 `no_shared_messages`，否则是 `overlap_unclear`。`from` 是结束最晚的那一段的最后一条（并列时取排在后面的段），`to` 是当前段的第一条。
4. 两种段都有的聊天，记一个 `clocks_differ`：`from` 是有 `utc` 的段里结束最晚的那一段的最后一条（并列时同上），`to` 是只有 `value` 的第一段的第一条。
5. 每条没有时间的消息，记一个 `no_time`。
6. 每个原件里，同一个聊天中时间比紧挨着的前一条早的地方，各记一个 `time_goes_back`。两条里有一条没有时间的，不比。
7. 每条消息里 `sha256` 为 `null` 的文件，各记一个 `file` 缺口。
8. 每个聊天里，`unread` 出现过的每个栏目，各记一个 `fields` 缺口。

## 6. 同一条消息再次出现时，怎么认出来

### 来源没有编号：比内容

转发包没有编号，只能比内容。接错会丢消息，所以宁可不接。

**只在使用者指明的同一个聊天里比。** 把两段错开着叠在一起，叠住的每一对都要相同：时间、名字、类型、正文。

- 带文件的比文件内容，不比文件名，因为没有依据保证每次转出的文件名都一样。有一边缺文件或文件损坏时，这一对算“不矛盾”。
- `channel` 的链接，微信每次转出都会换一个新的。两边的正文都以“一个空格加 `https://weixin.qq.com/sph/`，再加至少一个既不是空格也不是换行的字”这样的链接结尾、只有链接不同的，这一对也算“不矛盾”。

以下都成立才接：

1. 只有一种叠法成立。
2. 至少 3 对完全相同，只是“不矛盾”的不算。
3. 叠住的部分跨过至少两个不同的分钟。叠住的每一对都算，“不矛盾”的也算，因为它们的时间同样对得上。

第 3 条不只是经验。只要包里的消息是连着选的、时间不倒退，两个本来不重叠的包只可能在同一分钟里碰巧相同，所以跨过两个分钟的相同，一定是真的重叠。

时间倒退的包、没有时间的包，不参与接合，自成一段。原包按加入的先后依次接，已经接好的不会因为后来的包拆开。

接起来之后，每条消息只留一行：`id`、名字和正文取最早加入的那个包；文件连同文件名整个取自同一个包：第一份完好的；没有完好的，取第一份损坏的；都没有，取最早加入的那个包的；`own` 取各包一致的答案，有的包不知道就听知道的，互相矛盾就是 `null`（`cannot_tell`），都不知道时，原因取最早加入的那个包的。

给使用者的建议：**每次多选，都带上前一包最后的几条**，至少 3 条，并跨过两个不同的分钟。

### 来源有编号：比编号

过一阵再做一次备份，里面大多是存过的消息。应用相同、使用者自己的账号相同、聊天的账号相同、`source_number` 相同、准确时刻也相同，就是同一条，只留一行，在 `seen_in` 里加一个出处。内容以最早的原件为准，后来不一样的标 `differs`。两次备份有共同的消息，就接成一段；没有，就照第 5 节记缺口。

编号相同、时刻却不同，说明这个编号靠不住：两条都留，`source_number` 写 `null`（`cannot_tell`），原来的编号放进 `unread`。

有编号的来源和没有编号的来源之间，0.1 不接合，同一条会各存一份，由 `clocks_differ` 说明。

## 7. 微信转发包怎么读

微信菜单“转发到其他应用”交出一个 ZIP。0.1 按下面的样子读：

```text
聊天记录_20260503_214512.zip
  聊天记录.txt
  聊天记录内的图片、视频和文件/微信图片_202605032145_1.png
```

```text
·阿宁
2026年5月1日 09:03
明天几点？

·林小满
2026年5月1日 09:04
[图片] 微信图片_202605032145_1.png
```

**分条。** 开头的 BOM 去掉，`\r\n` 当作 `\n`。一条消息以“`·`名字”一行、“年月日 时:分”一行开头，前面是空行或者文件开头；缺了哪一样，都只是上一条的正文。名字可以是空的。两条之间隔一个空行，最后一条以一个换行结尾；除去这些，其余的空行都属于正文，正文也可以是空的。日期不可能存在（比如 13 月），算看不懂的排版。

只转一条时没有时间那一行：整份文字以“`·`名字”开头、下一行却不是时间，就整份当作一条没有时间的消息，`precision` 写 `unknown`。

**种类。** 按下面的顺序判断，括号后的空格都是一个：

1. 正文只有一行，是 `[图片]`、`[视频]` 或 `[文件]`，后面空一格接文件名：`image`、`video`、`file`。没写文件名的也算，文件名是 `null`（`source_gave_none`），按包里没有这个文件处理。
2. 正文以 `[链接]` 或 `[视频号]` 开头，后面不管有几行：`link`、`channel`。
3. 正文只有一行，以方括号括起的 1 到 20 个字开头，后面什么都没有，或者空一格再接别的，比如 `[语音] 12"`：`unsure`。
4. 其余都是 `text`。`[微笑]你好` 也是。

**文件。** ZIP 里的文件名是 UTF-8，有的打了 UTF-8 的标志（Mac），有的没打（iOS），两种都要能读。正文里的文件名，和包里各文件去掉文件夹之后的名字比，两边先做 Unicode NFC。包里每个完好的文件都存进 `media`，正文没提到的也存。

**编号、账号、准确时刻和时区。** 这种包从来不给，`source_number`、`from.account`、`utc`、`zone` 一律写 `null`（`source_gave_none`）。

**`own`。** 先看包里有没有时间倒退：有，整包都是 `null`（`cannot_tell`），不管有没有告知 `own_name`，因为可能有人贴了一段带你名字的聊天记录。否则，没告知 `own_name` 是 `null`（`person_did_not_say`）；告知了，名字相同是 `true`，不同是 `false`。要告知的是包里写的名字：群聊里，它可以和群里显示的昵称不一样。

这个样子最初的依据，是公开项目 [WeChatBridge](https://github.com/freestylefly/WeChatBridge)（MIT）设计文档里记录的一份真机样本（2026 年 10 月，iOS），本项目只参考了事实，没有使用它的代码。

**真包试过一次。** 2026 年 12 月，Mac 版微信 4.2.1，同一个群聊先后转出两包，28 条和 15 条，其中 13 条重叠。排版和上面写的一样，两个读取器都读通了。另外看到：

- 同一张图两次转出，内容一个字节都不差，文件名也一样，名字里的数字是那条消息的时间。只试了两张图，两次转出相隔三分钟，在同一台电脑上。
- 视频号写成 `[视频号] 账号名 链接`，链接每次转出都不同，所以有第 6 节的例外。
- 引用回复只有自己写的那句，被引用的话不在包里。
- “撤回了一条消息”这样的提示不在包里，也看不出少了它。
- 表情包只有 `[动画表情]` 四个字，没有图。微信自带的表情写成 `[Lol]` 这样的名字。两种都记成 `unsure`。
- 群名不在包里。发送者的名字和群里显示的昵称可以不一样，正文里 `@` 后面的却是昵称。

还没有依据的：`[视频]`、`[文件]` 和 `[链接]` 在真包里的写法，语音和通话怎么写，安卓是否一样，隔了很久或换一台设备再转，图片内容是否还相同。

### 手机备份（位置留好了，读取器还没有写）

使用者可以用手机厂商自己的程序做一份整机备份，一次拿到很多聊天。0.1 能装下它：编号、账号、准确时刻、备份的日期和系统版本、后来的备份里再次出现的消息、读不懂的栏目。**这只用编造的数据验证过：**[编造的备份](../samples/make_backup_archive.py)里，表的每一格都能从归档里原样还原。真的备份里有哪些栏目、哪个编号靠得住，要等写读取器时再定。

读取器只读使用者自己的、没有上锁的文件。遇到上锁的就停下，告诉使用者，不找密钥，也不往别的应用里装东西。

### 安全地打开

收到的 ZIP 不可信。读取器不按包里的名字往磁盘写文件，只用 sha256 命名。出现以下任何一种，整包拒收，归档不变：打不开或被截断；有加密；名字是绝对路径、带盘符，或含空段、`.`、`..`、反斜杠、控制字符；有符号链接；有重名（去掉文件夹之后比，不分大小写）；名字或正文不是 UTF-8；超过上限（整包 1 GiB，2000 个文件，解开后合计 2 GiB，`聊天记录.txt` 16 MiB）；没有 `聊天记录.txt` 或它损坏；看不懂的排版。单个图片或文件损坏不拒收，记成缺口。

## 8. 检查结果的写法

两个读取器用 `--json` 给出同样的结果，方便互相核对：

```json
{"ok": true,
 "counts": {"message": 100},
 "originals": 2, "media": 3,
 "order": "…",
 "gaps": [{"what": "file", "why": "not_in_package", "chat": "c1", "from": "…", "to": "…"}],
 "problems": []}
```

- `order`：按文件里的先后，取每条记录的 `id` 加 `\n`，连起来算 sha256。
- `gaps`：读取器**自己算出来的**缺口，只留这五个字段，按 `chat`、`from`、`to`、`what`、`why` 排序。
- `problems`：每项有 `code`，和文件有关的还有 `path`，按 `code`、`path` 排序。
  - `file_missing`、`file_changed`、`file_extra`：列在 `SHA256SUMS` 里却没有、内容变了、没列进去却多出来的文件。
  - `path_not_allowed`：第 1 节不许的路径或符号链接。
  - `version_unknown`、`manifest_wrong`、`records_wrong`、`gaps_wrong`：文件没坏，但内容不合本说明，或和原包对不上。
    - 清单的错：清单自己说不通；`counts` 和 `records.jsonl` 的行数对不上；`originals` 里的 `records` 和原包里的条数对不上；原包里完好的文件没有列进 `media`。
    - 记录的错：`records.jsonl` 和从原包重新读出来的不一样，包括少了一行、多了一行、换了先后。
    - 一处改动可能牵连几项，所以这几种 `code`，两个读取器报的不必完全一样，但必须都判为不通过，并且至少有一个相同。文件类的问题必须完全一样。
  - `code` 和 `path` 都相同的，只报一次。
- `SHA256SUMS` 不存在，记 `file_missing`；它自己读不懂或有重复的路径，记 `file_changed`；这两种情况下 `path` 都是 `SHA256SUMS`，并且不再往下看。`manifest.json` 和 `records.jsonl` 必须有，没有就算 `file_missing`。
- 有文件类的问题（`file_*`、`path_not_allowed`）时，不再核对内容。
- 只要 `problems` 不为空，`counts`、`originals`、`media`、`order`、`gaps` 都写 `null`，因为后面的结论已经不可信。这份结果不适用第 2 节的 `_why` 规则。
- 缺口和清单比的时候，比全部字段，个数也要一样。
- 转发包（来源是“`WeChat` 加 `forwarded_by_person`”的原件）重新读一遍，按第 6、7 节和记录逐条比，不管同一个聊天里还有没有别的原件。别的原件，读取器不打开，只核对校验值、缺口、第 4 节的字段和编号，以及段的先后，不查第 6 节怎么接的。这时序号和 `records` 对不上，算记录的错。
- 第 4 节末尾和第 5 节的规则，不分来源，都要查。
- 没有问题时程序退出码是 0，有问题是 1。缺口不算问题：有缺口的归档是诚实的归档。

校验值能发现“存下之后变了没有”，不能证明“来源给全了”，也不能防住故意连校验值一起改的人。

## 9. 0.1 没有解决的

- 引用和转发：正文里别人的话还没有单独标出来。用“自己的话”教模型时要当心这一点。微信转发包里的引用回复不带被引用的话，所以也看不出那句在回谁。
- 有人把聊天记录按上面的排版贴成一条消息，时间又恰好不倒退，读取器会把它拆成几条，分辨不出来。
- 使用者和群里另一个人显示的名字相同，分辨不出来。这种情况不要告知 `own_name`，让 `own` 保持未知。
- 在选的时候跳过了中间几条，或者中间有一条撤回了，包里看不出来。
- 转发包和备份里的同一条消息，还不会认成一条。
- 语音、通话、表情、系统提示还没有自己的种类，引用也没有自己的字段。
- 没有加密，没有签名。

## English summary

Your chats are yours, and another program should be able to read them without us. A social archive is a folder: `manifest.json`, `records.jsonl` (one JSON object per line), the untouched original files, extracted media named by hash, and a `SHA256SUMS` file. Every `null` must carry a sibling `_why`. Each source says whether its data may teach a model; `unknown` means no. Names are labels and never identify a person. Exact times and local clock times are kept apart when the time zone is unknown. Sources that number their messages are matched by number; unread columns are kept and listed as gaps. Overlapping packages without numbers are joined only when exactly one alignment fits, at least three messages are identical, and the overlap spans two different minutes. Gaps are listed and can be recomputed. WeChat gives a video-channel post a new link on every export, so that link alone never counts as a difference, nor as proof. Version 0.1 defines messages only. It has been tried on two real WeChat for Mac packages; everything else has been tested on made-up samples only.
