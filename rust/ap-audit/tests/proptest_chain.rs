use ap_audit::{pyjson::float_repr, Ledger};
use proptest::prelude::*;
use serde_json::json;

proptest! {
    #[test]
    fn any_single_field_change_breaks_the_chain(
        events in prop::collection::vec(("[a-z]{1,8}", "[A-Z_]{3,12}", 0i64..1000), 1..40),
        victim in any::<prop::sample::Index>(),
    ) {
        let mut ledger = Ledger::new();
        for (actor, event, n) in &events {
            ledger.append("run", event, actor, &json!({"n": n}));
        }
        prop_assert_eq!(ledger.verify(), (true, None));
        let idx = victim.index(ledger.len());
        ledger.entries_mut_for_tests()[idx].actor.push('!');
        prop_assert_eq!(ledger.verify(), (false, Some(idx as u64 + 1)));
    }

    #[test]
    fn float_repr_round_trips(f in any::<f64>().prop_filter("finite", |f| f.is_finite())) {
        let parsed: f64 = float_repr(f).parse().unwrap();
        prop_assert_eq!(parsed.to_bits(), f.to_bits());
    }
}
