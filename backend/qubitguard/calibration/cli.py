import argparse
import json
from pathlib import Path
from .models import CalibrationConfig
from .benchmark import run_calibration
from .reports import html_report, csv_report


def main():
    parser=argparse.ArgumentParser(description='Reproducible quantum calibration benchmark')
    parser.add_argument('config',type=Path)
    parser.add_argument('--output',type=Path,required=True,help='Directory for JSON, CSV and self-contained HTML report')
    args=parser.parse_args()
    config=CalibrationConfig.model_validate_json(args.config.read_text())
    last=[-1]
    def progress(done,total):
        pct=round(100*done/total)
        if pct//10!=last[0]: print(f'Calibration benchmark {pct}%',flush=True);last[0]=pct//10
    result=run_calibration(config,progress)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'results.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    (args.output/'timeline.csv').write_text(csv_report(result))
    (args.output/'report.html').write_text(html_report(result))
    print(f"Reports: {args.output.resolve()}\nData SHA-256: {result['provenance']['data_sha256']}")


if __name__=='__main__':main()
