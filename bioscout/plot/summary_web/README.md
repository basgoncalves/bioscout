# summary_web -- the trial summary page (single source)

| file                    | what                                                     |
|-------------------------|----------------------------------------------------------|
| `summaryhtml.js`        | the page: `summaryData()` + `summaryHtml()` -- edit HERE |
| `simfigs.js`            | `.sto` reader + EMG helpers the page imports             |
| `plotly-2.35.2.min.js`  | Plotly, inlined so pages open offline                    |

Used by
* `<trial>/summary.html` -- `bioscout plot trial_summary`, end of every run (`plot/trial_summary.py`)
* the live results page -- `bioscout.plot.live` serves this folder at `/bs/`
* bioscout_web -- `src/summarysrc.js` imports `summaryhtml.js` from
  `https://cdn.jsdelivr.net/gh/basgoncalves/bioscout@<ref>/bioscout/plot/summary_web/summaryhtml.js`
  at the commit pinned in `BIOSCOUT_REF`. After pushing a change here, bump that ref.

`simfigs.js` here is the summary page's own copy; bioscout_web's other figures
keep using bioscout_web's `src/simfigs.js`.
