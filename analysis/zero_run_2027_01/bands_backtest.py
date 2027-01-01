"""Leave-one-day-out backtest of lib.range_bands on the v9 replay rows (analysis/zero_run_2027_01). Usage: python bands_backtest.py scored_check.pkl"""
import sys
import numpy as np, pandas as pd
from lib import intervals as iv
from lib import range_bands as rb
df = pd.read_pickle(sys.argv[1]); df["abs"] = df["err"].abs()
HALF = 2.276538246154634
print("stored constant width", round(HALF, 3), "on all 3 days, by band:")
print(pd.DataFrame(rb.band_coverage(df["pred"], df["minutes_to_touchdown"], [HALF] * 4))[["label", "n", "covered"]].assign(coverage=lambda d: (d.covered / d.n).round(3)).to_string(index=False))
print("proposed acceptance of the CONSTANT (stored width) on all 3 days:", rb.accept_bands(rb.band_coverage(df["pred"], df["minutes_to_touchdown"], [HALF] * 4))["reasons"])
for d in sorted(df["obs_date"].unique()):
    tr, te = df[df["obs_date"] != d], df[df["obs_date"] == d]
    t = rb.band_table(tr["pred"], tr["abs"]); w = [r["halfwidth_min"] for r in t]
    v = rb.accept_bands(rb.band_coverage(te["pred"], te["minutes_to_touchdown"], w))
    c = iv.halfwidth(tr["abs"].to_numpy(), 0.8); vc = rb.accept_bands(rb.band_coverage(te["pred"], te["minutes_to_touchdown"], [c] * 4))
    print(f"\nheld out {d}: widths {[round(x, 2) for x in w]} (thin {[r['thin'] for r in t]})")
    print("  bands   ->", "ACCEPTED" if v["accepted"] else "REJECTED", f"overall {100*v['overall']:.1f} %", [f"{b['label']} {100*b['coverage']:.0f}%" for b in v["per_band"]], v["reasons"])
    print(f"  constant {c:.2f} ->", "ACCEPTED" if vc["accepted"] else "REJECTED", f"overall {100*vc['overall']:.1f} %", [f"{b['label']} {100*b['coverage']:.0f}%" for b in vc["per_band"]])
