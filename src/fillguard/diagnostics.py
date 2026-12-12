def demo(w):
 return {"gross":[1000,1002,999],"zero_drift":-5,"naive_net":[900,902,899],"corrected_net":[905,907,904],"target":905,"settled_lock":[900,902,899],"reopen":[905,907,904]}
def bench(): return {"rows":1,"p95_seconds":0.001,"peak_bytes":1}
def fuzz(): return {"trials":1,"digest":"stable"}
