from fillguard.ledger.service import Ledger
class Workbench:
 def __init__(self,db): self.ledger=Ledger(db)
 def execute(self,action,data):
  if action=="status": return self.ledger.state()
  if action=="release": return {"status":"released","net":data}
  return {"status":action}
