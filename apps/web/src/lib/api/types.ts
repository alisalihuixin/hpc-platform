/**
 * Thin re-export layer over the generated schema so the rest of the app never
 * imports `schema.d.ts` directly.
 */
import type { components } from './schema';

type Schemas = components['schemas'];

export type LoginRequest = Schemas['LoginRequest'];
export type LogoutRequest = Schemas['LogoutRequest'];
export type Message = Schemas['Message'];
export type RefreshRequest = Schemas['RefreshRequest'];
export type RoleRead = Schemas['RoleRead'];
export type Token = Schemas['Token'];
export type UserCreate = Schemas['UserCreate'];
export type UserList = Schemas['UserList'];
export type UserRead = Schemas['UserRead'];
export type UserUpdate = Schemas['UserUpdate'];

// F2 nodes
export type NodeStatus = Schemas['NodeStatus'];
export type NodeRead = Schemas['NodeRead'];
export type NodeList = Schemas['NodeList'];
export type NodeCreate = Schemas['NodeCreate'];
export type NodeUpdate = Schemas['NodeUpdate'];

// F3 quotas
export type QuotaRead = Schemas['QuotaRead'];
export type QuotaList = Schemas['QuotaList'];
export type QuotaUpdate = Schemas['QuotaUpdate'];

// F8.2 groups
export type GroupMemberRead = Schemas['GroupMemberRead'];
export type GroupCreate = Schemas['GroupCreate'];
export type GroupUpdate = Schemas['GroupUpdate'];
export type GroupMembersUpdate = Schemas['GroupMembersUpdate'];
export type GroupRead = Schemas['GroupRead'];
export type GroupList = Schemas['GroupList'];

// F4 jobs
export type JobStatus = Schemas['JobStatus'];
export type JobCreate = Schemas['JobCreate'];
export type JobRead = Schemas['JobRead'];
export type JobDetail = Schemas['JobDetail'];
export type JobList = Schemas['JobList'];

// F5 usage
export type UsageEventRead = Schemas['UsageEventRead'];
export type UserUsage = Schemas['UserUsage'];
export type UserUsageRank = Schemas['UserUsageRank'];
export type GroupUsageRanking = Schemas['GroupUsageRanking'];

// F6 reports
export type MonthlyBillingRow = Schemas['MonthlyBillingRow'];
export type MonthlyBillingReport = Schemas['MonthlyBillingReport'];
export type RefreshResult = Schemas['RefreshResult'];
export type DashboardReport = Schemas['DashboardReport'];
export type DashboardTotals = Schemas['DashboardTotals'];
export type DashboardTrendPoint = Schemas['DashboardTrendPoint'];
export type DashboardTopEntry = Schemas['DashboardTopEntry'];

// F7 audit
export type AuditLogRead = Schemas['AuditLogRead'];
export type AuditLogList = Schemas['AuditLogList'];

// 项目② 故障诊断
export type RunStatus = Schemas['RunStatus'];export type StepPhase = Schemas['StepPhase'];
export type AlertSeverity = Schemas['AlertSeverity'];
export type AlertStatus = Schemas['AlertStatus'];
export type AlertCreate = Schemas['AlertCreate'];
export type AlertRead = Schemas['AlertRead'];
export type DiagnosisCreate = Schemas['DiagnosisCreate'];
export type DiagnosisStepRead = Schemas['DiagnosisStepRead'];
export type DiagnosisRead = Schemas['DiagnosisRead'];
export type DiagnosisListItem = Schemas['DiagnosisListItem'];
export type DiagnosisList = Schemas['DiagnosisList'];

// D63 复核回流（手写类型——后端 schema.d.ts 尚未重新生成）
export interface DiagnosisReviewCreate {
  verdict: 'correct' | 'wrong';
  corrected_cause?: string | null;
}
export interface DiagnosisReviewRead {
  id: number;
  run_id: number;
  verdict: 'correct' | 'wrong';
  corrected_cause: string | null;
  reviewer_id: number | null;
  created_at: string;
}

// 前端监控（telemetry）
export type VitalSummary = Schemas['VitalSummary'];
export type TelemetrySummary = Schemas['TelemetrySummary'];
