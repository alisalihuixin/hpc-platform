# 超算中心智能助手前端（项目③）

面向超算中心知识问答的前端骨架，演示三条核心链路：

1. **SSE 流式渲染与中断**：`fetch` + `ReadableStream` 增量解析，`AbortController` 随时中断并保留已输出内容；
2. **来源引用卡片跳转原文**：回答中的 `[n]` 与来源卡片联动，点击后侧栏定位并高亮原文段落，可继续跳到独立原文页；
3. **拒答转人工**：命中知识库边界时明确拒答，展示转接队列与响应时效，并模拟创建人工工单。

## 启动

```bash
cd apps/assistant-web
npm install
npm run dev      # http://localhost:5174
```

无需启动后端：`vite.config.ts` 里的 `assistantMock()` 插件在 dev / preview 下挂载了
`POST /api/assistant/stream`，按提示词返回不同的 SSE 剧本。

```bash
npm run build    # vue-tsc 类型检查 + vite build
npm run preview  # 用构建产物预览（mock 接口同样可用）
```

## 目录

```
apps/assistant-web/
├── shared/                 # 前端与 mock 服务共用
│   ├── protocol.ts         # SSE 事件协议（meta/citation/delta/refusal/done/error）
│   └── corpus.ts           # 原文库（回答引用与原文页同源）
├── mock/sse-plugin.ts      # Vite 中间件：按剧本分帧推送
├── src/
│   ├── lib/sse-frames.ts   # 增量帧解析（断帧 / CRLF / 多行 data）
│   ├── composables/useAssistantStream.ts  # 发送、中断、消息状态机
│   ├── components/         # 消息、引用卡片、转人工卡片、来源侧栏、输入框
│   └── views/              # 问答页、原文页
└── vite.config.ts
```

## 演示脚本

| 输入 | 预期 |
|---|---|
| 训练任务排队很久是什么原因？ | 流式回答 + 2 张来源卡片 |
| GPU 卡时怎么计费？ | 流式回答 + 3 张来源卡片 |
| 资源组配额会被超卖吗？ | 流式回答 + 2 张来源卡片 |
| 能保证我的作业明天一定跑完吗？ | 拒答 + 转人工卡片 |

生成过程中点击「中断生成」可验证半截答案保留；点击任意来源卡片可验证侧栏高亮与原文页跳转。

## 边界

- 当前为 **mock 检索与生成**，没有真实 LLM / 向量库；替换真实后端时保持 `shared/protocol.ts` 的事件形状即可。
- 转人工只在前端模拟工单号，未接入工单系统。
- 生产部署时 mock 中间件不参与，`/api/assistant/stream` 应由网关转发到真实服务。
