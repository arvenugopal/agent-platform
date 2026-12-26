package agent_platform.safety

# Decision for one proposed agent tool call. The Rust guard (rust/ap-guard) evaluates
# this file in-process; its native rules and the Python engine are tested against it.
#
# input:
#   agent_name, tool_name, allowed_tools, risk_tier ("low"|"medium"|"critical"),
#   environment ("sandbox"|"dev"|"stage"|"prod"), autonomy_mode ("CRAWL"|"WALK"|"RUN"),
#   kill_switch_active, prompt_injection_detected, is_read_only

default decision := {
	"verdict": "deny",
	"reason": "Denied by default policy rule",
	"required_approver_role": "security-approvers",
}

is_allowed_tool if {
	some tool in input.allowed_tools
	tool == input.tool_name
}

critical_or_prod if input.risk_tier == "critical"

critical_or_prod if input.environment == "prod"

decision := {
	"verdict": "deny",
	"reason": "Kill switch is active; execution halted",
	"required_approver_role": "platform-team",
} if {
	input.kill_switch_active
}

decision := {
	"verdict": "deny",
	"reason": sprintf("Tool '%s' is not in agent '%s' allow-list", [input.tool_name, input.agent_name]),
	"required_approver_role": "security-approvers",
} if {
	not input.kill_switch_active
	not is_allowed_tool
}

decision := {
	"verdict": "deny",
	"reason": "Prompt injection signal blocked mutating tool invocation",
	"required_approver_role": "security-approvers",
} if {
	not input.kill_switch_active
	is_allowed_tool
	input.prompt_injection_detected
	not input.is_read_only
}

decision := {
	"verdict": "allow",
	"reason": sprintf("Read-only tool '%s' allowed under %s", [input.tool_name, input.autonomy_mode]),
	"required_approver_role": null,
} if {
	not input.kill_switch_active
	is_allowed_tool
	input.is_read_only
}

decision := {
	"verdict": "deny",
	"reason": "Critical/prod write action denied in CRAWL autonomy mode",
	"required_approver_role": "security-approvers",
} if {
	not input.kill_switch_active
	is_allowed_tool
	not input.is_read_only
	not input.prompt_injection_detected
	critical_or_prod
	input.autonomy_mode == "CRAWL"
}

decision := {
	"verdict": "needs_approval",
	"reason": "Critical/prod action always requires human approver sign-off",
	"required_approver_role": "security-approvers",
} if {
	not input.kill_switch_active
	is_allowed_tool
	not input.is_read_only
	not input.prompt_injection_detected
	critical_or_prod
	input.autonomy_mode != "CRAWL"
}

decision := {
	"verdict": "allow",
	"reason": sprintf("RUN mode allows validated non-prod action '%s'", [input.tool_name]),
	"required_approver_role": null,
} if {
	not input.kill_switch_active
	is_allowed_tool
	not input.is_read_only
	not input.prompt_injection_detected
	not critical_or_prod
	input.autonomy_mode == "RUN"
}

decision := {
	"verdict": "needs_approval",
	"reason": sprintf("Autonomy mode %s requires human review for '%s'", [input.autonomy_mode, input.tool_name]),
	"required_approver_role": "tech-leads",
} if {
	not input.kill_switch_active
	is_allowed_tool
	not input.is_read_only
	not input.prompt_injection_detected
	not critical_or_prod
	input.autonomy_mode != "RUN"
}
