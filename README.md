# Social Archive Portability

**让人们能够保存、使用和迁移自己的数字生活。**

我们希望建设一个由社区共同维护的开放项目：让人们把个人社交和通信资产保存到自己控制的空间，选择自己信任的 AI 助手，并在需要时迁移到其他应用或服务。微信和 WeChat 是计划研究的首批来源；长期目标面向更多平台。

> **项目状态：阶段 A 有了第一版。** 已有[归档格式 0.1 草案](docs/FORMAT.zh.md)、一套读写工具和一个独立读取器，用两个真的微信转发包试过，别的只在虚构样本上验证过，见[阶段 A 报告](docs/REPORT-A.zh.md)。尚无应用、实时同步或端到端迁移功能。源平台、客户端版本和数据类别的实际覆盖范围均待研究与验证。代码、文档和样本都用 [MIT 许可证](LICENSE)。治理方式待确定。

## 我们希望解决什么

人们在平台上积累的不只是消息，还有作品、照片、朋友圈、联系人、群组、共同经历，以及内容产生时的时间和地点。把它们存在自己手里，换手机、换应用时它们还在，想找的时候找得到，也能让自己选的 AI 帮忙。

我们的立场是：**用户应能够保存自己的记录，理解副本的完整程度，选择如何使用它们，并在可行时把它们带到别处。** 你的聊天是你的，交给哪个 AI、怎么用，由你决定。这是一项开放协作的长期目标；项目不以未经证明的“完整迁移”或“实时同步”作为既成事实。

## 我们希望保存的内容

- **通信与关系**：聊天、群组、联系人、用户填写的备注和标签，以及能够取得的对话与关系上下文。
- **朋友圈与个人作品**：文字、图片、视频、音频、评论、点赞和其他可取得的互动信息。
- **媒体和元数据**：可取得的原始附件、发表时间与时间精度、用户选择的地点，以及来源实际提供的 IP 地址或 IP 归属地。
- **来源与完整性**：记录数据来自哪里、何时取得、保存了什么、缺少什么，以及哪些范围尚无法判断。

缺失信息显示为未知，不用推测替代原始事实。联系人资料和互动历史可以作为用户持有的副本保存；在其他服务上重新建立可通信关系，还需要目标服务支持、对方确认或双方平台互通。

## 我们想建设什么

1. **来源适配器**：逐平台、版本和数据类型研究导入与增量更新，并公开经过验证的覆盖范围。
2. **本地个人资产库**：保存原始内容、结构化记录、附件和来源信息，支持备份、查看与恢复。
3. **用户和 AI 界面**：让人和用户选择的助手查看、搜索和处理用户授权的数据；权限范围由用户配置。
4. **开放迁移格式**：以公开文档描述数据结构，提供导出，并通过独立读取与恢复验证可迁移性。

这些是设计方向，不代表现在已经支持任何特定来源或客户端版本。[架构构思](docs/ARCHITECTURE.zh.md)描述候选结构，[路线图](docs/ROADMAP.zh.md)列出可验证的阶段目标。

## 开源与共同建设

我们希望社区一起建设这个面向个人数据自主权的新生态。我们欢迎不同背景的参与者帮助研究数据来源与兼容性、设计开放格式、改善界面与无障碍、编写导入和导出适配器、验证恢复质量、翻译文档以及审查隐私与安全。

开放协作不要求一开始解决所有问题。我们会记录每个能力的证据和边界，让每位贡献者可以从真实缺口开始，逐步扩大可保存、可使用和可迁移的范围。请参阅[愿景](docs/VISION.zh.md)与[贡献构思](CONTRIBUTING.md)。维护治理尚待确定。

请不要在公开问题、提交或测试样本中提供真实聊天、联系人、身份信息、账号密钥或个人数据。优先使用合成样本。

---

## English

Your chats are yours. Social Archive Portability is a proposed community-built project to help people preserve, use, and move their own social and communication records. It aims to provide a user-controlled local archive, choice of AI assistants, and a documented portable format. Weixin / WeChat are planned initial sources; other sources can be supported over time.

**Current status: a first version of stage A.** There is a draft archive format (0.1), one reader/writer and one independent reader, tried on two real WeChat packages and otherwise proven on made-up samples only. No application, live synchronization, or end-to-end migration exists. Code, documents and samples are under the [MIT License](LICENSE). The governance model remains to be decided.

We intend to cover messages, personal works, Moments, contacts, groups, media, available timestamps and locations, and source-provided IP-related information. Missing values and unknown coverage must remain visible. A local contact copy does not by itself recreate a reciprocal relationship on another service.

We welcome a future community of contributors working on source adapters, portable formats, independent restore tests, local AI interfaces, accessibility, privacy, security, and documentation. Use synthetic fixtures and never post private user records or credentials in public project materials.

- [Vision — 中文](docs/VISION.zh.md)
- [Architecture proposal — 中文](docs/ARCHITECTURE.zh.md)
- [Roadmap — 中文](docs/ROADMAP.zh.md)
- [Contribution outline](CONTRIBUTING.md)

<!-- OMYTEA_ORG_SYNC_README_START -->
> **Organization source of truth:** [`Omytea-Almighty/social-archive-portability`](https://github.com/Omytea-Almighty/social-archive-portability). Humans and agents must read [`ORG-SYNC.md`](ORG-SYNC.md) before working. Managed commit/rewrite hooks queue reviewed commits; ordinary direct push is denied; registered linked worktrees are supported. Automation never stages or commits dirty work, changes visibility, or bypasses hooks.
> This repository is public: every intentional commit is a publication decision. Secret scanning is not a privacy, PII, licensing, research, or commercial-sensitivity review.
<!-- OMYTEA_ORG_SYNC_README_END -->
