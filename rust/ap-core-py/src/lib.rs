//! `agent_platform_core`: the Rust side of agent-platform's safety layer, for Python.
//!
//! The Python modules in `safety/` call into this when `AP_CORE_BACKEND=rust`; their
//! public classes and functions keep the same names and behaviour either way.

use ap_audit::{now_isoformat, pyjson, ChainLink};
use ap_guard::{AutonomyMode, Environment, PolicyInput, RiskTier, Verdict};
use pyo3::create_exception;
use pyo3::exceptions::{PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyFloat, PyInt, PyList, PyString, PyTuple};
use serde_json::{Map, Number, Value};

create_exception!(agent_platform_core, BudgetExceeded, PyRuntimeError);

/// Convert a JSON-compatible Python object the way `json.dumps` would see it.
fn to_json(obj: &Bound<'_, PyAny>) -> PyResult<Value> {
    if obj.is_none() {
        return Ok(Value::Null);
    }
    if let Ok(b) = obj.cast::<PyBool>() {
        return Ok(Value::Bool(b.is_true()));
    }
    if obj.is_instance_of::<PyInt>() {
        if let Ok(i) = obj.extract::<i64>() {
            return Ok(Value::Number(i.into()));
        }
        if let Ok(u) = obj.extract::<u64>() {
            return Ok(Value::Number(u.into()));
        }
        return Err(PyValueError::new_err("integer outside the 64-bit range"));
    }
    if let Ok(f) = obj.cast::<PyFloat>() {
        let v = f.value();
        return Number::from_f64(v).map(Value::Number).ok_or_else(|| {
            PyValueError::new_err("NaN and infinity are not supported in audit payloads")
        });
    }
    if let Ok(s) = obj.cast::<PyString>() {
        return Ok(Value::String(s.to_str()?.to_owned()));
    }
    if let Ok(d) = obj.cast::<PyDict>() {
        let mut map = Map::with_capacity(d.len());
        for (k, v) in d.iter() {
            let key = k
                .cast::<PyString>()
                .map_err(|_| PyTypeError::new_err("audit payload keys must be strings"))?
                .to_str()?
                .to_owned();
            map.insert(key, to_json(&v)?);
        }
        return Ok(Value::Object(map));
    }
    if let Ok(l) = obj.cast::<PyList>() {
        return l
            .iter()
            .map(|v| to_json(&v))
            .collect::<PyResult<Vec<_>>>()
            .map(Value::Array);
    }
    if let Ok(t) = obj.cast::<PyTuple>() {
        return t
            .iter()
            .map(|v| to_json(&v))
            .collect::<PyResult<Vec<_>>>()
            .map(Value::Array);
    }
    Err(PyTypeError::new_err(format!(
        "Object of type {} is not JSON serializable",
        obj.get_type().name()?
    )))
}

/// `json.dumps(obj, sort_keys=True, separators=(",", ":"))`, done in Rust.
#[pyfunction]
fn canonical_json(obj: &Bound<'_, PyAny>) -> PyResult<String> {
    Ok(pyjson::dumps_sorted(&to_json(obj)?))
}

#[pyfunction]
fn entry_hash(
    seq: u64,
    run_id: &str,
    event_type: &str,
    actor: &str,
    payload_json: &str,
    timestamp: &str,
    prev_hash: &str,
) -> String {
    ap_audit::entry_hash(
        seq,
        run_id,
        event_type,
        actor,
        payload_json,
        timestamp,
        prev_hash,
    )
}

/// Serialize the payload, stamp the time and hash the entry in one call.
/// Returns `(payload_json, timestamp, entry_hash)`.
#[pyfunction]
#[pyo3(signature = (seq, run_id, event_type, actor, payload, prev_hash, timestamp=None))]
fn seal_entry(
    seq: u64,
    run_id: &str,
    event_type: &str,
    actor: &str,
    payload: &Bound<'_, PyAny>,
    prev_hash: &str,
    timestamp: Option<String>,
) -> PyResult<(String, String, String)> {
    let payload_json = pyjson::dumps_sorted(&to_json(payload)?);
    let timestamp = timestamp.unwrap_or_else(now_isoformat);
    let hash = ap_audit::entry_hash(
        seq,
        run_id,
        event_type,
        actor,
        &payload_json,
        &timestamp,
        prev_hash,
    );
    Ok((payload_json, timestamp, hash))
}

/// Reads the hashed fields straight off a Python entry object.
struct PyLink {
    seq: u64,
    prev_hash: String,
    entry_hash: String,
    recomputed: String,
}

impl ChainLink for PyLink {
    fn seq(&self) -> u64 {
        self.seq
    }
    fn prev_hash(&self) -> &str {
        &self.prev_hash
    }
    fn entry_hash(&self) -> &str {
        &self.entry_hash
    }
    fn recompute(&self) -> String {
        self.recomputed.clone()
    }
}

fn link_from(entry: &Bound<'_, PyAny>) -> PyResult<PyLink> {
    let seq: u64 = entry.getattr("seq")?.extract()?;
    let prev_hash: String = entry.getattr("prev_hash")?.extract()?;
    let recomputed = ap_audit::entry_hash(
        seq,
        &entry.getattr("run_id")?.extract::<String>()?,
        &entry.getattr("event_type")?.extract::<String>()?,
        &entry.getattr("actor")?.extract::<String>()?,
        &entry.getattr("payload_json")?.extract::<String>()?,
        &entry.getattr("timestamp")?.extract::<String>()?,
        &prev_hash,
    );
    Ok(PyLink {
        seq,
        prev_hash,
        entry_hash: entry.getattr("entry_hash")?.extract()?,
        recomputed,
    })
}

/// Verify a sequence of entry objects. Returns `(True, None)` or `(False, seq)`.
#[pyfunction]
fn verify_chain(entries: &Bound<'_, PyAny>) -> PyResult<(bool, Option<u64>)> {
    let mut links = Vec::new();
    for item in entries.try_iter()? {
        links.push(link_from(&item?)?);
    }
    Ok(match ap_audit::first_broken(links) {
        None => (true, None),
        Some(seq) => (false, Some(seq)),
    })
}

#[pyclass(name = "PrivateDataChannel", module = "agent_platform_core")]
struct PyPrivateDataChannel {
    inner: ap_scrub::PrivateDataChannel,
}

#[pymethods]
impl PyPrivateDataChannel {
    #[new]
    fn new() -> Self {
        Self {
            inner: ap_scrub::PrivateDataChannel::new(),
        }
    }

    fn scrub_for_prompt(&mut self, text: &str) -> (String, Vec<String>) {
        self.inner.scrub_for_prompt(text)
    }

    fn resolve_token(&self, token: &str) -> Option<String> {
        self.inner.resolve_token(token).map(str::to_string)
    }

    fn clear(&mut self) {
        self.inner.clear()
    }
}

#[pyfunction]
fn scan_for_prompt_injection(text: &str) -> Vec<&'static str> {
    ap_scrub::scan_for_prompt_injection(text)
}

#[allow(clippy::too_many_arguments)]
fn build_input(
    agent_name: String,
    tool_name: String,
    allowed_tools: Vec<String>,
    risk_tier: &str,
    environment: &str,
    autonomy_mode: &str,
    kill_switch_active: bool,
    prompt_injection_detected: bool,
) -> PyResult<PolicyInput> {
    Ok(PolicyInput {
        agent_name,
        tool_name,
        allowed_tools,
        risk_tier: risk_tier
            .parse::<RiskTier>()
            .map_err(PyValueError::new_err)?,
        environment: environment
            .parse::<Environment>()
            .map_err(PyValueError::new_err)?,
        autonomy_mode: autonomy_mode
            .parse::<AutonomyMode>()
            .map_err(PyValueError::new_err)?,
        kill_switch_active,
        prompt_injection_detected,
    })
}

fn decision_dict<'py>(py: Python<'py>, d: &ap_guard::Decision) -> PyResult<Bound<'py, PyDict>> {
    let out = PyDict::new(py);
    out.set_item(
        "verdict",
        match d.verdict {
            Verdict::Allow => "allow",
            Verdict::NeedsApproval => "needs_approval",
            Verdict::Deny => "deny",
        },
    )?;
    out.set_item("reason", &d.reason)?;
    out.set_item("autonomy_mode", d.autonomy_mode.to_string())?;
    out.set_item(
        "required_approver_role",
        d.required_approver_role.as_deref(),
    )?;
    Ok(out)
}

/// Native-rule decision. Returns a dict with the `PolicyDecision` fields.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn evaluate_policy<'py>(
    py: Python<'py>,
    agent_name: String,
    tool_name: String,
    allowed_tools: Vec<String>,
    risk_tier: &str,
    environment: &str,
    autonomy_mode: &str,
    kill_switch_active: bool,
    prompt_injection_detected: bool,
) -> PyResult<Bound<'py, PyDict>> {
    let input = build_input(
        agent_name,
        tool_name,
        allowed_tools,
        risk_tier,
        environment,
        autonomy_mode,
        kill_switch_active,
        prompt_injection_detected,
    )?;
    decision_dict(py, &ap_guard::evaluate_native(&input))
}

#[pyfunction]
fn is_read_only_tool(tool_name: &str) -> bool {
    ap_guard::is_read_only_tool(tool_name)
}

/// The repo's Rego policy, evaluated in-process.
#[pyclass(name = "RegoPolicy", module = "agent_platform_core")]
struct PyRegoPolicy {
    inner: ap_guard::RegoPolicy,
}

#[pymethods]
impl PyRegoPolicy {
    #[new]
    #[pyo3(signature = (path, rule="data.agent_platform.safety.decision"))]
    fn new(path: &str, rule: &str) -> PyResult<Self> {
        let source = std::fs::read_to_string(path)
            .map_err(|e| PyValueError::new_err(format!("cannot read {path}: {e}")))?;
        let inner = ap_guard::RegoPolicy::from_source(path, &source, rule)
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        Ok(Self { inner })
    }

    #[allow(clippy::too_many_arguments)]
    fn evaluate<'py>(
        &mut self,
        py: Python<'py>,
        agent_name: String,
        tool_name: String,
        allowed_tools: Vec<String>,
        risk_tier: &str,
        environment: &str,
        autonomy_mode: &str,
        kill_switch_active: bool,
        prompt_injection_detected: bool,
    ) -> PyResult<Bound<'py, PyDict>> {
        let input = build_input(
            agent_name,
            tool_name,
            allowed_tools,
            risk_tier,
            environment,
            autonomy_mode,
            kill_switch_active,
            prompt_injection_detected,
        )?;
        let decision = self
            .inner
            .evaluate(&input)
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        decision_dict(py, &decision)
    }
}

#[pyclass(name = "BudgetTracker", module = "agent_platform_core")]
struct PyBudgetTracker {
    inner: ap_guard::BudgetTracker,
}

#[pymethods]
impl PyBudgetTracker {
    #[new]
    fn new(run_budget_usd: f64) -> Self {
        Self {
            inner: ap_guard::BudgetTracker::new(run_budget_usd),
        }
    }

    fn record_usage(
        &mut self,
        agent_name: &str,
        tokens: u64,
        cost_usd: f64,
        agent_token_limit: u64,
    ) -> PyResult<()> {
        self.inner
            .record_usage(agent_name, tokens, cost_usd, agent_token_limit)
            .map_err(|e| BudgetExceeded::new_err(e.0))
    }

    #[getter]
    fn run_budget_usd(&self) -> f64 {
        self.inner.run_budget_usd
    }

    #[getter]
    fn total_tokens(&self) -> u64 {
        self.inner.total_tokens
    }

    #[getter]
    fn total_cost_usd(&self) -> f64 {
        self.inner.total_cost_usd
    }

    #[getter]
    fn agent_tokens<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let out = PyDict::new(py);
        for (k, v) in &self.inner.agent_tokens {
            out.set_item(k, v)?;
        }
        Ok(out)
    }
}

#[pymodule]
fn agent_platform_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add("GENESIS_HASH", ap_audit::GENESIS_HASH)?;
    m.add("BudgetExceeded", m.py().get_type::<BudgetExceeded>())?;
    m.add_function(wrap_pyfunction!(canonical_json, m)?)?;
    m.add_function(wrap_pyfunction!(entry_hash, m)?)?;
    m.add_function(wrap_pyfunction!(seal_entry, m)?)?;
    m.add_function(wrap_pyfunction!(verify_chain, m)?)?;
    m.add_function(wrap_pyfunction!(scan_for_prompt_injection, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_policy, m)?)?;
    m.add_function(wrap_pyfunction!(is_read_only_tool, m)?)?;
    m.add_class::<PyPrivateDataChannel>()?;
    m.add_class::<PyRegoPolicy>()?;
    m.add_class::<PyBudgetTracker>()?;
    Ok(())
}
