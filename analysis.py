
#analysis.py
#Step 6: answer the project questions from the database and save charts.


import sqlite3
import sys

# Don't create __pycache__ folders
sys.dont_write_bytecode = True

import matplotlib
matplotlib.use("Agg")   # save charts to files without opening a window
import matplotlib.pyplot as plt
import pandas as pd

import config

BLUE, ORANGE, GRAY = "#257de0", "#f47230", "#666666"

QUESTIONS = {
    "by_condition": """
        SELECT condition,
               COUNT(*) AS hospitals,
               SUM(excess_readmission_ratio IS NOT NULL) AS reported,
               ROUND(100.0 * SUM(excess_readmission_ratio IS NULL) / COUNT(*), 1) AS pct_not_reported,
               ROUND(AVG(excess_readmission_ratio), 3) AS avg_err,
               ROUND(100.0 * SUM(excess_readmission_ratio > 1)
                     / SUM(excess_readmission_ratio IS NOT NULL), 1) AS pct_worse
        FROM readmissions_view GROUP BY condition ORDER BY pct_worse DESC""",
    "by_ownership": """
        SELECT ownership,
               COUNT(DISTINCT facility_id) AS hospitals,
               SUM(excess_readmission_ratio IS NOT NULL) AS reported,
               ROUND(AVG(excess_readmission_ratio), 3) AS avg_err,
               ROUND(100.0 * SUM(excess_readmission_ratio > 1)
                     / SUM(excess_readmission_ratio IS NOT NULL), 1) AS pct_worse
        FROM readmissions_view WHERE ownership IS NOT NULL AND ownership != 'Other'
        GROUP BY ownership ORDER BY pct_worse DESC""",
    "by_star_rating": """
        SELECT star_rating,
               COUNT(DISTINCT facility_id) AS hospitals,
               ROUND(AVG(excess_readmission_ratio), 3) AS avg_err,
               ROUND(100.0 * SUM(excess_readmission_ratio > 1)
                     / SUM(excess_readmission_ratio IS NOT NULL), 1) AS pct_worse
        FROM readmissions_view WHERE star_rating IS NOT NULL
        GROUP BY star_rating ORDER BY star_rating""",
    "by_state": """
        SELECT state,
               COUNT(DISTINCT facility_id) AS hospitals,
               SUM(excess_readmission_ratio IS NOT NULL) AS reported,
               ROUND(100.0 * SUM(excess_readmission_ratio > 1)
                     / SUM(excess_readmission_ratio IS NOT NULL), 1) AS pct_worse
        FROM readmissions_view GROUP BY state HAVING reported >= 50
        ORDER BY pct_worse DESC""",
    "worse_on_every_condition": """
        SELECT facility_id, facility_name, state, ownership,
               COUNT(*) AS conditions_reported, ROUND(AVG(excess_readmission_ratio), 3) AS avg_err
        FROM readmissions_view WHERE excess_readmission_ratio IS NOT NULL
        GROUP BY facility_id
        HAVING conditions_reported >= 3 AND MIN(excess_readmission_ratio) > 1
        ORDER BY avg_err DESC""",
    "pipeline_runs": "SELECT * FROM etl_runs ORDER BY run_id",
}


def bar_chart(df, label_col, value_col, title, filename):
    """Horizontal bar chart with a dashed line at 50%."""
    fig, ax = plt.subplots(figsize=(7, 0.4 * len(df) + 1.3), dpi=150)
    ax.barh(df[label_col].astype(str), df[value_col], color=BLUE, height=0.6)
    for y, value in enumerate(df[value_col]):
        ax.text(value + 0.5, y, f"{value:.1f}%", va="center", fontsize=8)
    ax.axvline(50, color=GRAY, linestyle="--", linewidth=1)
    ax.invert_yaxis()   # first row at the top
    ax.set_title(title, loc="left", fontsize=11)
    ax.set_xlabel("% of reported results worse than expected (ERR > 1.0)", color=GRAY, fontsize=9)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0, labelsize=9)
    ax.margins(x=0.1)
    fig.tight_layout()
    fig.savefig(config.OUTPUT_DIR / filename)
    plt.close(fig)


def err_histogram(conn):
    err = pd.read_sql("SELECT excess_readmission_ratio AS err FROM readmissions_view "
                      "WHERE excess_readmission_ratio IS NOT NULL", conn)["err"].clip(0.6, 1.5)
    bins = [x / 100 for x in range(60, 152, 2)]
    fig, ax = plt.subplots(figsize=(7, 3.2), dpi=150)
    ax.hist(err[err <= 1], bins=bins, color=BLUE, edgecolor="white",
            label=f"As or better than expected ({(err <= 1).sum():,})")
    ax.hist(err[err > 1], bins=bins, color=ORANGE, edgecolor="white",
            label=f"Worse than expected ({(err > 1).sum():,})")
    ax.axvline(1.0, color=GRAY, linestyle="--", linewidth=1)
    ax.set_title("Excess readmission ratio, all hospitals and conditions", loc="left", fontsize=11)
    ax.set_xlabel("Excess readmission ratio (clipped to 0.6-1.5)", color=GRAY, fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(config.OUTPUT_DIR / "chart_err_distribution.png")
    plt.close(fig)


def main():
    if not config.DB_PATH.exists():
        print("No database found. Run main.py first.")
        return
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    pd.set_option("display.width", 150)

    results = {}
    for name, query in QUESTIONS.items():
        results[name] = pd.read_sql(query, conn)
        results[name].to_csv(config.OUTPUT_DIR / f"{name}.csv", index=False)

    for name in ["by_condition", "by_ownership", "by_star_rating"]:
        print(f"\n=== {name} ===")
        print(results[name].to_string(index=False))

    states = results["by_state"]
    print(f"\n=== by_state (top 5 and bottom 5 of {len(states)} states with 50+ results) ===")
    print(pd.concat([states.head(5), states.tail(5)]).to_string(index=False))
    print(f"\nHospitals worse than expected on EVERY condition they report: "
          f"{len(results['worse_on_every_condition'])}")

    # Charts
    err_histogram(conn)
    stars = results["by_star_rating"].assign(star_rating=lambda d: d["star_rating"].astype(int).astype(str) + " star")
    bar_chart(stars, "star_rating", "pct_worse", "Results worse than expected, by star rating",
              "chart_star_rating.png")
    bar_chart(results["by_ownership"], "ownership", "pct_worse",
              "Results worse than expected, by ownership", "chart_ownership.png")
    bar_chart(pd.concat([states.head(8), states.tail(8)]), "state", "pct_worse",
              "Highest and lowest states (50+ reported results)", "chart_states.png")
    conn.close()
    print(f"\nCharts and tables saved in {config.OUTPUT_DIR}")


if __name__ == "__main__":
    main()
