"""Local recommendations and optional nearest-neighbor novelty detection."""
from dataclasses import dataclass
import heapq
import math
import os
from statistics import median


REQUIRED = 65
# Fields in Overview.samples: monotonic seconds, CPU, RAM, download, upload, GPU.
# Floors keep tiny differences in nearly idle readings from dominating distances.
FEATURES = {
    1: ("CPU",6.0),
    2: ("Memory",2.0),
    3: ("Download",0.9),
    4: ("Upload",0.9),
    5: ("GPU",6.0),
}


@dataclass(frozen=True)
class Change:
    feature: str
    baseline: float
    current: float


def transform(key,value):
    return math.log2(1 + value/65536) if key in (3,4) else value


def novelty(samples):
    """Fit on this session only, holding out the latest five observations.

    Calibrate the 6-neighbor distance with leave-one-out distances. Only surface
    upward changes when the new point also exceeds a robust per-metric threshold.
    """
    if len(samples)<REQUIRED:
        raise ValueError(f"Need {REQUIRED} readings for a baseline.")
    data = list(samples)[-300:]
    past,latest = data[:-5],data[-5:]
    columns = [k for k in FEATURES if all(s[k] is not None and math.isfinite(s[k]) for s in data)]
    if not columns:
        raise ValueError("No complete measurement series available.")
    usual = [median(row[k] for row in past) for k in columns]
    now = [median(row[k] for row in latest) for k in columns]
    center = [transform(k,v) for k,v in zip(columns,usual)]
    scales = [max(FEATURES[k][1],1.4826*median(abs(transform(k,r[k])-m) for r in past))
              for k,m in zip(columns,center)]

    def norm(values):
        return tuple((transform(k,v)-m)/scale for k,v,m,scale in zip(columns,values,center,scales))

    training = [norm(r[k] for k in columns) for r in past]
    test = norm(now)
    def distance(point,skip=None):
        neighbors = heapq.nsmallest(6,(math.dist(point,x) for j,x in enumerate(training) if j!=skip))
        return sum(neighbors)/len(neighbors)

    scores = sorted(distance(x,i) for i,x in enumerate(training))
    limit = max(2.5,scores[math.ceil(.95*len(scores))-1])
    if distance(test)<=limit:
        return []
    return [Change(FEATURES[k][0],a,b) for k,a,b,z in zip(columns,usual,now,test) if z>=3]


@dataclass(frozen=True)
class Tip:
    title: str
    body: str
    destination: str
    action: str


def tight_drives(volumes):
    system = os.environ.get("SystemDrive","C:").casefold()
    return sorted((d for d in volumes if d[1]>=90),
                  key=lambda d:(d[0].rstrip("\\").casefold()!=system,d[2]))


def suggestions(samples, gpu, startup, events, disk_report):
    tips = []
    recent = list(samples)[-30:]
    if disk_report and disk_report.groups:
        from storage import size_text
        tips.append(Tip(f"{size_text(disk_report.extra)} in matching copies",
                        "Some copies may be intentional backups. Review the locations before changing anything.",
                        "Storage","Review sets"))
    if len(recent)>=20:
        for idx,name,limit,action in [
            (2,"Memory",88,"Sort processes by memory use. Save work before closing apps you recognize."),
            (1,"CPU",85,"Check the busiest processes. Rendering, compiling or gaming can explain high load."),
            (5,"GPU",92,"Check the GPU column in Task Manager. High load is expected during games or rendering.")
        ]:
            values = [r[idx] for r in recent if r[idx] is not None]
            if len(values)>=20 and median(values)>=limit:
                tips.append(Tip(f"{name} usage near {median(values):.0f}% over {len(values)} readings",
                                action,"taskmgr","Task Manager"))
    if gpu.used and gpu.total and gpu.used/gpu.total>=.9:
        tips.append(Tip("Video memory is nearly full",
                        "If a game or render is stuttering, review texture resolution and other GPU workloads.",
                        "Hardware","View hardware"))
    if events:
        from collections import Counter
        (source,number),count = Counter((r["Source"],r["Id"]) for r in events).most_common(1)[0]
        if count>=3:
            tips.append(Tip(f"Event {number} repeated {count} times",
                            f"Review the timestamps from {source} in your loaded event history. Past errors may be resolved.",
                            "Event history","Review events"))
    if startup:
        total = sum(row.status=="Enabled" for row in startup)
        if total>=5:
            tips.append(Tip(f"{total} startup entries appear enabled",
                            "If sign-in is slow, review optional launchers. Leave security software and drivers alone.",
                            "Startup apps","Review apps"))
    if not tips:
        tips.append(Tip("Check for persistent issues",
                        "A saved diagnostic snapshot lets you compare system events and readings after your next change.",
                        "Diagnostics","Diagnostics"))
    return tips
