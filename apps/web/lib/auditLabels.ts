/** 留痕中文化：禁止直接渲染数据库 action 字段名；未知 action 兜底「其他操作」。 */
const ACTION_LABEL: Record<string, string> = {
  login: "登录", logout: "退出", login_failed: "登录失败",
  account_create: "建账号", account_disable: "停用账号", account_enable: "启用账号",
  password_reset: "重置密码", password_change: "改密码",
  person_create: "建档", person_update: "改档案",
  tip_create: "提出新做法", tip_review: "复核做法",
  assist_session: "沟通辅助", feedback_confirm: "确认反馈",
  event_confirm: "确认记录", event_revise: "修改记录",
  followup_close: "办结待跟进", handover_claim: "认领待跟进",
  intent_session: "意图会话", intent_feedback: "意图反馈",
  case_confirm: "确认了护理案例", case_draft: "起草护理案例", case_retire: "废弃护理案例",
  case_weight: "调整案例权重",
  consent_given: "登记授权", consent_withdrawn: "撤回授权",
  ethics_review_register: "登记伦理审查", case_export: "案例出院",
  notice_create: "登记知情告知", model_switch: "切换模型总开关",
  kb_upload: "上传知识库文档", kb_review_confirmed: "审核通过知识库文档",
  kb_review_retired: "废弃知识库文档", kb_review_rejected: "驳回知识库文档",
  elder_voice_refused: "拒录老人语音（闸未放行）", elder_voice_transcribe: "老人语音转写",
  voice_transcribe: "语音转写", voice_llm_polish: "语音方言顺句",
  family_voice_register: "登记亲情音色", family_voice_withdraw: "撤回亲情音色",
  family_voice_speak: "亲情音色播报",
  chat_ask: "工作台对话", qa_tool: "问答工具调用",
};

const MODEL_STATUS_LABEL: Record<string, string> = {
  used: "已调用", not_requested: "未请求", blocked_consent: "未授权拦截",
  safety_hold: "安全优先未调用", switch_off: "总开关关", unconfigured: "未配置",
  disabled: "未启用", error: "调用失败", timeout: "超时", contract_failed: "契约失败退离线",
  ready: "就绪",
};

export function labelFor(action: string): string {
  return ACTION_LABEL[action] ?? "其他操作";
}

export function modelStatusLabel(status: string): string {
  return MODEL_STATUS_LABEL[status] ?? "其他状态";
}
