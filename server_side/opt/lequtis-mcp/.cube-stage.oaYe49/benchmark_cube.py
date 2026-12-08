"""Fixed harmless local-only benchmark; failed observations are retained."""
import cube,json,time,statistics
from datetime import datetime,timezone
def benchmark():
    suite=[
      ("Classify as FRUIT or ANIMAL. Output only the label. Object: apple.","FRUIT"),
      ("Classify as FRUIT or ANIMAL. Output only the label. Object: cat.","ANIMAL"),
      ("Classify as FRUIT or ANIMAL. Output only the label. Object: banana.","FRUIT"),
      ("Classify as FRUIT or ANIMAL. Output only the label. Object: dog.","ANIMAL"),
      ("Classify as FRUIT or ANIMAL. Output only the label. Object: orange.","FRUIT"),
      ("Classify as FRUIT or ANIMAL. Output only the label. Object: horse.","ANIMAL"),
    ]
    rows=[]
    for prompt,wanted in suite:
        t=time.monotonic()
        try:
            d=cube.request("/v1/chat/completions",{"model":str(cube.MODEL),"messages":[{"role":"user","content":prompt}],"temperature":0,"max_tokens":12,"stream":False},timeout=15)
            got=d["choices"][0]["message"]["content"].strip()
            rows.append({"prompt":prompt,"expected":wanted,"observed":got,"pass":got==wanted,"elapsed_s":round(time.monotonic()-t,3)})
        except Exception as e:
            rows.append({"prompt":prompt,"expected":wanted,"pass":False,"error":type(e).__name__,"elapsed_s":round(time.monotonic()-t,3)})
    r={"schema":"lequtis.cube.capability-evidence.v1","utc":datetime.now(timezone.utc).isoformat(),"model_id":str(cube.MODEL),"fingerprint":cube.fingerprint(),"capability":"enum_classification_fixture","pass":all(x["pass"] for x in rows),"pass_count":sum(x["pass"] for x in rows),"test_count":len(rows),"median_elapsed_s":statistics.median(x["elapsed_s"] for x in rows),"results":rows,"scope":"FRUIT/ANIMAL fixture only; no general classification or tool-use claim"}
    p=cube.BASE/"cube_enum_receipt.json";p.write_text(json.dumps(r,indent=2)+"\n")
    print(json.dumps({k:v for k,v in r.items() if k!="results"}))
if __name__=="__main__":benchmark()
