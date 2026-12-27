from __future__ import annotations

import streamlit as st

import re
import socket
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Tuple
from styler import Styler


TS_RE = re.compile(r"^(\S+)\s+\S+\s+(.*)$")
KV_RE = re.compile(r"\b([A-Z]+)=([^\s]*)")
FLAGS = ("SYN", "ACK", "FIN", "RST", "PSH", "URG")


def parse_timestamp(raw: str) -> Optional[datetime]:
    """Parse ISO-8601 syslog timestamp (with or without timezone)."""
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def parse_line(line: str) -> dict:
    line = line.rstrip("\r\n")
    ts: Optional[datetime] = None
    msg = line

    m = TS_RE.match(line)
    if m:
        ts = parse_timestamp(m.group(1))
        msg = m.group(2)

    kv = dict(KV_RE.findall(msg))
    detected_flags = [
        f
        for f in FLAGS
        if re.search(rf"(?:^|\s|RES=0x[0-9a-fA-F]+\s+){f}(?:\s|$)", msg)
    ]

    return {
        "ts": ts,
        "msg": msg,
        "is_intrusion": "Intrusion ->" in msg,
        "src": kv.get("SRC"),
        "dst": kv.get("DST"),
        "proto": kv.get("PROTO"),
        "spt": kv.get("SPT"),
        "dpt": kv.get("DPT"),
        "ttl": kv.get("TTL"),
        "len": kv.get("LEN"),
        "in_if": kv.get("IN"),
        "out_if": kv.get("OUT"),
        "flags": detected_flags,
    }


class DnsCache:
    """Cached, non-blocking-ish reverse DNS resolver."""

    def __init__(self, ttl_seconds: int = 3600, timeout_seconds: float = 0.75) -> None:
        self.ttl_seconds = ttl_seconds
        self.timeout_seconds = timeout_seconds
        self._cache: Dict[str, Tuple[float, str]] = {}
        self._executor = ThreadPoolExecutor(max_workers=4)

    def _lookup_ptr(self, ip: str) -> str:
        old_timeout = socket.getdefaulttimeout()
        try:
            socket.setdefaulttimeout(self.timeout_seconds)
            host, _, _ = socket.gethostbyaddr(ip)
            return host
        except Exception:
            return "-"
        finally:
            socket.setdefaulttimeout(old_timeout)

    def resolve_many(self, ips: list[str]) -> Dict[str, str]:
        now = time.monotonic()
        results: Dict[str, str] = {}
        pending: Dict[str, object] = {}

        for ip in ips:
            cached = self._cache.get(ip)
            if cached and (now - cached[0]) < self.ttl_seconds:
                results[ip] = cached[1]
            else:
                pending[ip] = self._executor.submit(self._lookup_ptr, ip)

        for ip, fut in pending.items():
            try:
                host = fut.result(timeout=self.timeout_seconds + 0.25)
            except Exception:
                host = "-"
            self._cache[ip] = (now, host)
            results[ip] = host

        return results

    def close(self) -> None:
        self._executor.shutdown(wait=False)


class RouterLogs:
    FILE_NAME: str = "/var/log/dsl-g225.log"

    @staticmethod
    def render_report(
        *,
        total_entries: int,
        first_ts: Optional[datetime],
        last_ts: Optional[datetime],
        window_events: deque,
        src_counts: Counter,
        proto_counts: Counter,
        dpt_counts: Counter,
        flag_counts: Counter,
        ttl_counts: Counter,
        iface_counts: Counter,
        intrusion_count: int,
        other_count: int,
        dns_cache: DnsCache,
        top_n: int,
    ) -> str:
        now_utc = datetime.now(timezone.utc)
        cutoff_1h = now_utc - timedelta(hours=1)

        while window_events and window_events[0] < cutoff_1h:
            window_events.popleft()

        last_hour_count = len(window_events)
        # Average entries per hour over the last hour (normalized to the elapsed fraction of that hour)
        if window_events:
            span_last_h = max(
                (now_utc - window_events[0]).total_seconds() / 3600.0, 1 / 60.0
            )
            avg_last_hour = last_hour_count / min(span_last_h, 1.0)
        else:
            avg_last_hour = 0.0

        # Overall average entries per hour since monitoring began
        if first_ts and last_ts:
            elapsed_hours = max((last_ts - first_ts).total_seconds() / 3600.0, 1 / 60.0)
            avg_per_hour = total_entries / elapsed_hours
        else:
            elapsed_hours = 0.0
            avg_per_hour = float(total_entries)

        top_srcs = src_counts.most_common(top_n)
        dns_map = dns_cache.resolve_many([ip for ip, _ in top_srcs if ip])

        st.subheader("Router Logs Summary")
        st.table(
            {
                "DSL-G225 Log Summary": f"{now_utc.astimezone().isoformat(timespec='seconds')}",
                "Total entries": f"{total_entries}",
                "Elapsed": f"{elapsed_hours:.2f} h",
                "Avg/hr (overall)": f"{avg_per_hour:.2f}",
                "Last 1h count": f"{last_hour_count} (rate: {avg_last_hour:.2f}/hr)",
                "Classification: Intrusion": f"{intrusion_count}",
                "Other kernel/log": f"{other_count}",
            }
        )

        with st.expander("Top Source IPs (with PTR)", expanded=False):
            if top_srcs:
                for ip, cnt in top_srcs:
                    ptr = dns_map.get(ip, "-")
                    st.write(f"{ip:<16} {cnt:>6}   {ptr}")
            else:
                st.write.append("None yet")

        with st.expander("Protocols", expanded=False):
            if proto_counts:
                st.write(", ".join(f"{k}: {v}" for k, v in proto_counts.most_common()))
            else:
                st.write("None yet")

        with st.expander("Interesting Metadata", expanded=False):
            if dpt_counts:
                top_dpts = ", ".join(f"{p} ({c})" for p, c in dpt_counts.most_common(6))
                st.write(f"Top destination ports: {top_dpts}")
            if flag_counts:
                top_flags = ", ".join(
                    f"{fl} ({c})" for fl, c in flag_counts.most_common(6)
                )
                st.write(f"TCP flags: {top_flags}")
            if ttl_counts:
                top_ttls = ", ".join(f"{t} ({c})" for t, c in ttl_counts.most_common(5))
                st.write(f"Common TTLs: {top_ttls}")
            if iface_counts:
                top_if = ", ".join(
                    f"{pair} ({c})" for pair, c in iface_counts.most_common(4)
                )
                st.write(f"Interfaces (IN->OUT): {top_if}")

    @staticmethod
    def show_logs():
        total_entries = 0
        intrusion_count = 0
        other_count = 0
        first_ts: Optional[datetime] = None
        last_ts: Optional[datetime] = None

        window_events: deque = deque()
        src_counts: Counter = Counter()
        proto_counts: Counter = Counter()
        dpt_counts: Counter = Counter()
        flag_counts: Counter = Counter()
        ttl_counts: Counter = Counter()
        iface_counts: Counter = Counter()
        dns_cache = DnsCache(timeout_seconds=60 * 60)

        with open(RouterLogs.FILE_NAME, "r") as log:
            for raw_line in log.readlines():
                entry = parse_line(raw_line)
                ts = entry["ts"] or datetime.now(timezone.utc)

                total_entries += 1
                if entry["is_intrusion"]:
                    intrusion_count += 1
                else:
                    other_count += 1

                if first_ts is None or ts < first_ts:
                    first_ts = ts
                if last_ts is None or ts > last_ts:
                    last_ts = ts

                window_events.append(ts)

                if entry["src"]:
                    src_counts[entry["src"]] += 1
                if entry["proto"]:
                    proto_counts[entry["proto"]] += 1
                if entry["dpt"]:
                    dpt_counts[entry["dpt"]] += 1
                if entry["ttl"]:
                    ttl_counts[entry["ttl"]] += 1
                if entry["in_if"] or entry["out_if"]:
                    iface_counts[
                        f"{entry['in_if'] or '-'}->{entry['out_if'] or '-'}"
                    ] += 1
                for fl in entry["flags"]:
                    flag_counts[fl] += 1

        RouterLogs.render_report(
            total_entries=total_entries,
            first_ts=first_ts,
            last_ts=last_ts,
            window_events=window_events,
            src_counts=src_counts,
            proto_counts=proto_counts,
            dpt_counts=dpt_counts,
            flag_counts=flag_counts,
            ttl_counts=ttl_counts,
            iface_counts=iface_counts,
            intrusion_count=intrusion_count,
            other_count=other_count,
            dns_cache=dns_cache,
            top_n=10,  # TODO?
        )

        dns_cache.close()

    @staticmethod
    def show_raw_logs():
        """Show the raw router logs."""
        with open(RouterLogs.FILE_NAME, "r") as f:
            st.code(f.read())


def show_router_logs():
    """Show items of interest from the router logs."""
    Styler.add_header("Router Logs", "images/router.png")
    checkbox = st.checkbox("Show RAW file")
    if checkbox:
        RouterLogs.show_raw_logs()
    else:
        RouterLogs.show_logs()
