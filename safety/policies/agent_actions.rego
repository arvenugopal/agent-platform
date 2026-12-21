package agent_platform.safety

default decision := {
  "verdict": "deny",
  "reason": "Denied by default OPA rule",
  "required_approver_role": "security-approvers"
}

is_allowed_tool if {
  some tool in input.allowed_tools
  tool == input.tool_name
}

decision := {
  "verdict": "deny",
  "reason": "Kill switch is active",
  "required_approver_role": "platform-team"
} if {
  input.kill_switch_active
}

decision := {
  "verdict": "deny",
  "reason": sprintf("Tool '%s' is not in agent allow-list", [input.tool_name]),
  "required_approver_role": "security-approvers"
} if {
  not input.kill_switch_active
  not is_allowed_tool
}

decision := {
  "verdict": "deny",
  "reason": "Prompt injection signal blocked mutating execution",
  "required_approver_role": "security-approvers"
} if {
  not input.kill_switch_active
  is_allowed_tool
  input.prompt_injection_detected
  not input.is_read_only
}

decision := {
  "verdict": "allow",
  "reason": sprintf("Read-only tool '%s' permitted under %s", [input.tool_name, input.autonomy_mode]),
  "required_approver_role": null
} if {
  not input.kill_switch_active
  is_allowed_tool
  input.is_read_only
}

decision := {
  "verdict": "deny",
  "reason": "Critical or prod mutation denied in CRAWL autonomy mode",
  "required_approver_role": "security-approvers"
} if {
  not input.kill_switch_active
  is_allowed_tool
  not input.is_read_only
  not input.prompt_injection_detected
  (input.risk_tier == "critical" ; input.environment == "prod")
  input.autonomy_mode == "CRAWL"
}

decision := {
  "verdict": "needs_approval",
  "reason": "Critical or production action always requires human approver sign-off",
  "required_approver_role": "security-approvers"
} if {
  not input.kill_switch_active
  is_allowed_tool
  not input.is_read_only
  not input.prompt_injection_detected
  (input.risk_tier == "critical" ; input.environment == "prod")
  input.autonomy_mode != "CRAWL"
}

decision := {
  "verdict": "allow",
  "reason": "RUN mode allows validated low/medium non-prod tool execution",
  "required_approver_role": null
} if {
  not input.kill_switch_active
  is_allowed_tool
  not input.is_read_only
  not input.prompt_injection_detected
  input.risk_tier != "critical"
  input.environment != "prod"
  input.autonomy_mode == "RUN"
}

decision := {
  "verdict": "needs_approval",
  "reason": sprintf("Autonomy mode %s requires human review for %s", [input.autonomy_mode, input.tool_name]),
  "required_approver_role": "tech-leads"
} if {
  not input.kill_switch_active
  is_allowed_tool
  not input.is_read_only
  not input.prompt_injection_detected
  input.risk_tier != "critical"
  input.environment != "prod"
  input.autonomy_mode != "RUN"
}
