"""Portable, offline calibration reports from recorded data only."""
import csv
import io
import json
from html import escape

import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

COLORS={'none':'#94a3b8','periodic':'#8b72e8','adaptive':'#19b6a1','gp':'#e3a34d'}


def csv_report(result):
    output=io.StringIO();writer=csv.writer(output)
    writer.writerow(['seed','policy','cycle','calibration_shots','evaluation_shots','action','frequency_mhz','amplitude','true_frequency_mhz','true_gain','frequency_error_mhz','amplitude_error','gate_infidelity','heldout_validation_error','within_target'])
    for replicate in result['replicates']:
        for r in replicate['timeline']:
            writer.writerow([replicate['seed'],replicate['policy'],r['step'],r['calibration_shots_used'],r['evaluation']['shots'],r['action'],r['control']['frequency_mhz'],r['control']['amplitude'],r['truth']['frequency_mhz'],r['truth']['drive_gain'],r['frequency_error_mhz'],r['amplitude_error'],r['gate_infidelity'],r['evaluation']['error_rate'],r['within_target']])
    return output.getvalue()


def html_report(result):
    fragments=[]
    for metric,title,ylabel in [('gate_infidelity','Exact simulated X-pi gate infidelity','Infidelity'),('frequency_error_mhz','Frequency tracking error','MHz'),('calibration_shots_used','Measurement cost','Cumulative calibration shots')]:
        figure=go.Figure()
        for summary in result['summary']:
            traces=[r for r in result['replicates'] if r['policy']==summary['policy']]
            x=[r['step'] for r in traces[0]['timeline']]
            y=[sum(r['timeline'][i][metric] for r in traces)/len(traces) for i in range(len(x))]
            figure.add_scatter(x=x,y=y,name=summary['label'],mode='lines+markers',line={'color':COLORS[summary['policy']]})
        figure.update_layout(title=title,xaxis_title='Cycle',yaxis_title=ylabel,template='plotly_white',height=360,margin={'t':50,'b':65})
        fragments.append(figure.to_html(full_html=False,include_plotlyjs=False,config={'displaylogo':False}))
    headers=['Policy','Calibration shots','Mean gate infidelity','Held-out error','Time in target']
    rows=[]
    for s in result['summary']:
        m=s['metrics'];rows.append('<tr>'+''.join(f'<td>{escape(v)}</td>' for v in [s['label'],f"{m['calibration_shots']['mean']:,.0f}",f"{m['mean_gate_infidelity']['mean']:.5g}",f"{m['mean_validation_error']['mean']:.2%}",f"{m['target_fraction']['mean']:.1%}"])+'</tr>')
    config=escape(json.dumps(result['config'],indent=2))
    provenance=escape(json.dumps(result['provenance'],indent=2))
    details=[]
    for r in result['replicates']:
        for event in r['events']:
            fits={kind:data['fit'] for kind,data in event['experiments'].items()}
            details.append(f"<details><summary>Seed {r['seed']} · {escape(r['policy'])} · cycle {event['step']} · {'accepted' if event['accepted'] else 'rejected'}</summary><pre>{escape(json.dumps(fits,indent=2))}</pre></details>")
    # The figure data and scripts are generated from server-owned records, not
    # request HTML. User-entered names/configuration are escaped above.
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>QubitGuard calibration report</title>
<style>body{{font:16px system-ui;color:#23334a;margin:40px auto;padding:0 24px;max-width:1100px}}h1{{color:#6250a4}}p{{line-height:1.7}}table{{width:100%;border-collapse:collapse;font-size:14px}}td,th{{text-align:left;padding:12px;border-bottom:1px solid #e6e8ee}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f5fa;padding:18px;font-size:12px}}summary{{cursor:pointer;padding:14px;border-bottom:1px solid #ddd}}.note{{background:#f3effa;padding:16px}}</style>
<h1>QubitGuard / Calibration benchmark</h1><h2>{escape(result['config']['name'])}</h2><p>Simulated single-qubit calibration under {escape(result['config']['scenario'])} drift. {len(result['config']['seeds'])} independent scenario seeds, {result['config']['steps']} cycles per strategy. Offline report; no external assets or network required.</p>
<p class="note">All strategies share physical drift paths and the same per-seed calibration shot ceiling. Evaluation shots are independent and reported separately. Hidden ground truth scores performance but is never passed to a controller. Results are a simulation benchmark, not hardware measurements or randomized benchmarking.</p>
<table><thead><tr>{''.join('<th>'+v+'</th>' for v in headers)}</tr></thead><tbody>{''.join(rows)}</tbody></table>
<script>{get_plotlyjs()}</script>{''.join(fragments)}
<h2>Statistical comparison</h2><p>Plots show means across seeds. JSON includes marginal and paired 95% Student-t intervals across seed-level metrics. With one seed, these intervals are unavailable. Small samples can produce wide intervals; no policy is guaranteed to outperform periodic calibration.</p><pre>{escape(json.dumps(result['paired_comparisons'],indent=2))}</pre>
<h2>Empirical interval coverage</h2><p>Descriptive coverage at policy-selected calibration events, including flagged fits. Repeated fits are correlated; these counts do not certify nominal 95% coverage.</p><pre>{escape(json.dumps({s["policy"]:s.get("fit_diagnostics", {"note":"Not recorded by this run version"}) for s in result["summary"]},indent=2))}</pre><h2>Fit diagnostics</h2>{''.join(details)}<h2>Configuration</h2><pre>{config}</pre><h2>Reproducibility</h2><pre>{provenance}</pre></html>'''
