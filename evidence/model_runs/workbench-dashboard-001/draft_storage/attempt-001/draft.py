import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

class WorkbenchStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.history_path = data_dir / 'history.jsonl'
        self.custom_cases_dir = data_dir / 'custom_cases'
        self.lock = threading.Lock()
        self._ensure_dirs()

    def _ensure_dirs(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.custom_cases_dir.mkdir(parents=True, exist_ok=True)

    def validate_case_id(self, case_id: str) -> str:
        if not re.match(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$', case_id):
            raise ValueError("Invalid case ID format")
        if any(part in case_id for part in ('..', '.', '/')):
            raise ValueError("Case ID contains traversal or invalid characters")
        if case_id.endswith('.'):
            raise ValueError("Case ID cannot end with a dot")
        if case_id.upper() in ('CON', 'PRN', 'AUX', 'NUL', 'COM1', 'COM2', 'COM3', 'COM4', 'COM5', 'COM6', 'COM7', 'COM8', 'COM9', 'LPT1', 'LPT2', 'LPT3', 'LPT4', 'LPT5', 'LPT6', 'LPT7', 'LPT8', 'LPT9'):
            raise ValueError("Case ID is a Windows reserved name")
        return case_id

    def append_run(self, request_obj: Optional[dict], http_status: int, roundtrip_ms: float, cache: str, provenance_key: str, report: Any, *, label: str = '', case_id: str = '', source: str = 'live') -> dict:
        with self.lock:
            run_id = str(uuid.uuid4())
            timestamp_utc = datetime.datetime.utcnow().isoformat()
            engine = report.evidence.engine if hasattr(report, 'evidence') and hasattr(report.evidence, 'engine') else (request_obj['options']['engine'] if request_obj and 'options' in request_obj and 'engine' in request_obj['options'] else 'unknown')
            artifact_kind = report.evidence.artifact_kind if hasattr(report, 'evidence') and hasattr(report.evidence, 'artifact_kind') else 'unknown'
            entrypoint = report.evidence.entrypoint if hasattr(report, 'evidence') and hasattr(report.evidence, 'entrypoint') else 'unknown'
            overall_status = report.results[0].overall_status if hasattr(report, 'results') and len(report.results) > 0 else 'unknown'
            assurance = report.results[0].assurance if hasattr(report, 'results') and len(report.results) > 0 else 'unknown'
            all_proven = report.results[0].all_proven if hasattr(report, 'results') and len(report.results) > 0 else False
            witness_validated = report.results[0].witness_validated if hasattr(report, 'results') and len(report.results) > 0 else False
            worker_ms = report.evidence.elapsed_ms if hasattr(report, 'evidence') and hasattr(report.evidence, 'elapsed_ms') else 0
            artifact_hash = report.evidence.artifact_hash if hasattr(report, 'evidence') and hasattr(report.evidence, 'artifact_hash') else 'unknown'
            spec_hash = report.evidence.spec_hash if hasattr(report, 'evidence') and hasattr(report.evidence, 'spec_hash') else 'unknown'
            reason = report.results[0].reason if hasattr(report, 'results') and len(report.results) > 0 else (report.detail if hasattr(report, 'detail') else (report.error if hasattr(report, 'error') else 'unknown'))

            report_summary = {
                'overall_status': overall_status,
                'summary': report.summary if hasattr(report, 'summary') else 'unknown',
                'results': [{k: v for k, v in r.items() if k not in ('stdout', 'limitations')} for r in report.results]
            }

            run_record = {
                'run_id': run_id,
                'timestamp_utc': timestamp_utc,
                'source': source,
                'case_id': case_id,
                'label': label,
                'engine': engine,
                'artifact_kind': artifact_kind,
                'entrypoint': entrypoint,
                'overall_status': overall_status,
                'assurance': assurance,
                'all_proven': all_proven,
                'witness_validated': witness_validated,
                'cache': cache,
                'worker_ms': worker_ms,
                'http_ms': roundtrip_ms,
                'artifact_hash': artifact_hash,
                'spec_hash': spec_hash,
                'reason': reason,
                'request': request_obj,
                'report_summary': report_summary
            }

            with open(self.history_path, 'a') as f:
                f.write(json.dumps(run_record) + '\n')

            return run_record

    def list_runs(self, limit: int = 200, engine: str | None = None, status: str | None = None, source: str | None = None) -> List[Dict]:
        with self.lock:
            runs = []
            with open(self.history_path, 'r') as f:
                for line in f:
                    run = json.loads(line)
                    if (engine is None or run['engine'] == engine) and (status is None or run['overall_status'] == status) and (source is None or run['source'] == source):
                        runs.append(run)
            runs.sort(key=lambda x: x['timestamp_utc'], reverse=True)
            return runs[:limit]

    def clear_runs(self) -> int:
        with self.lock:
            if self.history_path.exists():
                self.history_path.unlink()
            self.history_path.touch()
            return len(list(self.list_runs()))

    def compute_metrics(self, runs: List[Dict]) -> Dict:
        total_runs = len(runs)
        verdict_counts = {status: 0 for status in ['PROVEN', 'CHECKED_INSTANCE', 'VIOLATED', 'POTENTIAL_VIOLATION', 'BOUNDED_VERIFIED', 'INCONCLUSIVE', 'UNSUPPORTED', 'ERROR']}
        for run in runs:
            verdict_counts[run['overall_status']] += 1

        cache_hits = sum(1 for run in runs if run['cache'] == 'HIT')
        cache_hit_rate = cache_hits / total_runs if total_runs > 0 else 0

        violated_count = verdict_counts['VIOLATED']
        witnesses_validated = sum(run['witness_validated'] for run in runs)
        witness_valid_rate = witnesses_validated / total_runs if total_runs > 0 else 0

        http_latency_ms = self._compute_latency_stats([run['http_ms'] for run in runs])
        worker_latency_ms = self._compute_latency_stats([run['worker_ms'] for run in runs])

        by_capability = {}
        for run in runs:
            engine = run['engine']
            if engine not in by_capability:
                by_capability[engine] = {
                    'count': 0,
                    'proven': 0,
                    'violated': 0,
                    'checked_instance': 0,
                    'inconclusive': 0,
                    'unsupported': 0,
                    'error': 0,
                    'http_p50_ms': None,
                    'http_p95_ms': None,
                    'worker_p50_ms': None
                }
            by_capability[engine]['count'] += 1
            by_capability[engine][run['overall_status'].lower()] += 1

        timeline = runs[:50]

        return {
            'total_runs': total_runs,
            'verdict_counts': verdict_counts,
            'cache_hits': cache_hits,
            'cache_hit_rate': cache_hit_rate,
            'violated_count': violated_count,
            'witnesses_validated': witnesses_validated,
            'witness_valid_rate': witness_valid_rate,
            'http_latency_ms': http_latency_ms,
            'worker_latency_ms': worker_latency_ms,
            'by_capability': by_capability,
            'timeline': timeline
        }

    def _compute_latency_stats(self, latencies: List[float]) -> Dict:
        if not latencies:
            return {
                'count': 0,
                'p50': None,
                'p95': None,
                'max': None,
                'mean': None
            }
        latencies.sort()
        count = len(latencies)
        p50 = latencies[count // 2] if count % 2 != 0 else (latencies[count // 2 - 1] + latencies[count // 2]) / 2
        p95 = latencies[int(count * 0.95)]
        max_latency = latencies[-1]
        mean_latency = sum(latencies) / count
        return {
            'count': count,
            'p50': p50,
            'p95': p95,
            'max': max_latency,
            'mean': mean_latency
        }

    def export_runs_csv(self, runs: List[Dict]) -> str:
        import csv
        import io
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            'run_id', 'timestamp_utc', 'source', 'case_id', 'label', 'engine', 'artifact_kind', 'entrypoint',
            'overall_status', 'assurance', 'all_proven', 'witness_validated', 'cache', 'worker_ms', 'http_ms',
            'artifact_hash', 'spec_hash', 'reason'
        ])
        for run in runs:
            writer.writerow([
                run['run_id'], run['timestamp_utc'], run['source'], run['case_id'], run['label'], run['engine'],
                run['artifact_kind'], run['entrypoint'], run['overall_status'], run['assurance'], run['all_proven'],
                run['witness_validated'], run['cache'], run['worker_ms'], run['http_ms'], run['artifact_hash'],
                run['spec_hash'], run['reason']
            ])
        return output.getvalue()

    def list_custom_cases(self) -> List[Dict]:
        with self.lock:
            cases = []
            for case_file in self.custom_cases_dir.iterdir():
                if case_file.is_file() and case_file.suffix == '.json':
                    with open(case_file, 'r') as f:
                        case = json.load(f)
                        cases.append(case)
            return cases

    def save_custom_case(self, title: str, capability: str, request_obj: dict, notes: str = '', case_id: str | None = None) -> Dict:
        if not title:
            raise ValueError("Title cannot be empty")
        if not request_obj or 'artifact' not in request_obj or 'specification' not in request_obj or 'obligations' not in request_obj or 'options' not in request_obj:
            raise ValueError("Request object must contain artifact, specification, obligations, and options")

        if case_id is None:
            case_id = str(uuid.uuid4())
        else:
            case_id = self.validate_case_id(case_id)

        case = {
            'case_id': case_id,
            'title': title,
            'capability': capability,
            'request_obj': request_obj,
            'notes': notes
        }

        case_file = self.custom_cases_dir / f'{case_id}.json'
        with self.lock:
            with open(case_file.with_suffix('.tmp'), 'w') as f:
                json.dump(case, f)
            os.replace(case_file.with_suffix('.tmp'), case_file)

        return case

    def delete_custom_case(self, case_id: str) -> bool:
        case_id = self.validate_case_id(case_id)
        case_file = self.custom_cases_dir / f'{case_id}.json'
        with self.lock:
            if case_file.exists():
                case_file.unlink()
                return True
            return False
