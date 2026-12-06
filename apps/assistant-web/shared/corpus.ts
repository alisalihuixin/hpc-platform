/**
 * Mock 原文库：前端原文页与 mock 检索服务共用同一份数据，
 * 保证「回答里的引用」和「跳转后的原文」始终对得上。
 */

export interface SourceParagraph {
  anchor: string
  heading: string
  text: string
}

export interface SourceDoc {
  id: string
  title: string
  category: string
  updatedAt: string
  paragraphs: SourceParagraph[]
}

export const SOURCE_DOCS: SourceDoc[] = [
  {
    id: 'scheduling',
    title: '超算中心作业调度与排队管理办法',
    category: '调度规则',
    updatedAt: '2026-09-12',
    paragraphs: [
      {
        anchor: 'p-1',
        heading: '一、调度总则',
        text: '中心采用「配额优先 + 公平分享」的两级调度策略。作业提交后先进入所属资源组的待调度队列，调度器每 30 秒扫描一次空闲 GPU，按组配额余量与提交时间排序分配。',
      },
      {
        anchor: 'p-2',
        heading: '二、队列与优先级',
        text: '队列分为 debug、normal、long 三类。debug 队列单作业最长 30 分钟，normal 队列最长 72 小时，long 队列需提前申请。同一用户在同一队列内并发运行作业数不超过 4 个。',
      },
      {
        anchor: 'p-3',
        heading: '三、排队时长估算',
        text: '排队时长主要受三方面影响：目标 GPU 型号的空闲卡数、所属组剩余配额、以及队列内优先级更高的作业数量。A100-80G 在每日 09:00–18:00 为高峰时段，平均排队 2–6 小时；夜间通常 30 分钟内可起。',
      },
      {
        anchor: 'p-4',
        heading: '四、抢占与回填',
        text: 'normal 队列开启回填调度：当队首大作业资源不足时，允许小作业在不推迟队首作业的前提下插空运行。long 队列作业不支持抢占。',
      },
    ],
  },
  {
    id: 'billing',
    title: 'GPU 卡时计费与结算规则',
    category: '计费规则',
    updatedAt: '2026-10-01',
    paragraphs: [
      {
        anchor: 'p-1',
        heading: '一、计费单位',
        text: '按「GPU 卡时」计费，1 卡时 = 1 张 GPU 卡 × 1 小时。系统按分钟粒度采集用量，单作业不足 1 分钟按 1 分钟计，结算时向上取整到分钟。',
      },
      {
        anchor: 'p-2',
        heading: '二、费率快照',
        text: '费率按卡型与资源组合同价快照，在作业开始运行时锁定。A100-80G 标准价为 12 元/卡时，V100-32G 为 6 元/卡时；教育合作组按 7 折结算。费率调整只影响调整后开始的作业。',
      },
      {
        anchor: 'p-3',
        heading: '三、结算与冲正',
        text: '每月 1 日生成上月账单，用量流水只增不改。作业取消或异常终止时，已消耗部分照常计费，未消耗的预留用量以冲正流水返还至组配额。',
      },
      {
        anchor: 'p-4',
        heading: '四、配额用尽与欠费',
        text: '组配额用尽后新作业会被拒绝（409），不会产生欠费。账期结束后 15 日内未结清的，暂停该组提交权限。',
      },
    ],
  },
  {
    id: 'account',
    title: '账号、资源组与配额管理办法',
    category: '账号与配额',
    updatedAt: '2026-08-20',
    paragraphs: [
      {
        anchor: 'p-1',
        heading: '一、账号体系',
        text: '账号与统一身份认证绑定，一人一号。账号分为 user 与 admin 两类角色；admin 可管理节点、资源组与配额，操作全部写入审计日志。',
      },
      {
        anchor: 'p-2',
        heading: '二、资源组与配额',
        text: '每个资源组按卡型设置 GPU 上限，组内成员共享配额。提交作业时系统在事务内原子预扣配额，配额不足直接拒绝，不存在超卖。',
      },
      {
        anchor: 'p-3',
        heading: '三、配额调整',
        text: '管理员可在管理端调整组配额，调整立即生效，但不会终止正在运行的作业。降配后已运行作业仍按原配额占用至结束。',
      },
      {
        anchor: 'p-4',
        heading: '四、配额释放',
        text: '作业进入终态（completed / failed / cancelled）后 30 秒内释放占用的配额与节点槽位。若 60 秒后仍未释放，可通过工单反馈。',
      },
    ],
  },
]

export function findDoc(docId: string): SourceDoc | undefined {
  return SOURCE_DOCS.find((doc) => doc.id === docId)
}

export function findParagraph(docId: string, anchor: string): SourceParagraph | undefined {
  return findDoc(docId)?.paragraphs.find((paragraph) => paragraph.anchor === anchor)
}
