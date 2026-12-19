# 共建构思 / Contribution outline

这个项目希望通过开放协作，让用户更容易保存、使用并迁移自己的社交和通信资产。目前只有阶段 A 的第一版，以下是拟议的协作方式，不表示公开贡献流程或软件能力已经上线。

## 可以参与的方向

- **数据与格式**：梳理消息、朋友圈、个人作品、联系人、群、媒体和元数据，提出开放格式和可互相读取的例子。
- **来源适配**：研究不同平台、客户端和版本能够提供哪些数据，记录来源、条件、缺失及验证结果。
- **用户与 AI 界面**：改进本地浏览、搜索、辅助功能、用户授权和 AI 助手接口。
- **导出与恢复**：构建独立读取器、兼容性测试、附件校验和迁移完整性报告。
- **质量与信任**：检查数据丢失、重复导入、错误归属、权限、隐私、依赖许可证、可复现构建和恢复流程。
- **社区与文档**：编写安装说明、翻译、教学材料和无障碍指南，帮助新贡献者上手。

一项好的贡献可以很小：一个清楚的失败案例、一份合成样本、一个可复现的测试、对文档的纠正，或对实现中某项能力边界的独立验证，都有价值。

## 提出问题或改进

建议提供：目标与使用场景、操作系统和来源版本、可以公开的最小合成样本、预期行为、实际结果，以及适当的复现步骤。区分亲自验证、来源自述和尚未核实的推测。

不要在公开 issue、拉取请求、日志或样本中放入真实聊天、朋友圈、联系人、手机号、邮箱、账号标识、凭据、密钥、数据库或其他人的隐私信息。需要真实数据验证时，由数据持有人自行决定是否参与，并优先在其控制的设备上进行；公开证据采用经检查的合成或脱敏材料。

## 协作原则

- 以用户自主选择、数据可迁移和可检验的结果为共同目标。
- 尊重其他贡献者与用户；讨论不同意见时关注证据、影响和可执行方案。
- 保留来源许可和必要署名；不把上游自述、合成演示或某个版本的结果说成全平台能力。
- 提交新能力时说明支持范围和已知缺口，并尽可能附带测试与独立恢复方法。
- 不默认启动数据采集、外发内容或替用户联系其他人。助手可以在用户设置的权限内工作。

本项目用 [MIT 许可证](LICENSE)，你交来的贡献也按 MIT 发布。具体治理、问题模板、代码审查方式和漏洞私报渠道还没有确定。

## English

Planned contribution areas include data models, source adapters, local and AI interfaces, accessibility, independent export/restore tests, privacy and security, documentation, and translation. Small reproducible improvements are welcome.

Use synthetic fixtures. Do not post private conversations, contacts, personal identifiers, credentials, keys, or real user archives in public project materials. Describe what was actually tested, preserve applicable licenses and attribution, and identify known gaps. The project is under the [MIT License](LICENSE), and contributions are published under the same license. Formal governance is not yet decided.
