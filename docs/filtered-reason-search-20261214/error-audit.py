"""Bounded new-container log audit, without persisting raw requests or tokens."""
import subprocess,json,re
raw=subprocess.run(['docker','logs','--since','10m','ltdata-backend-1'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,check=True).stdout
errors=[];writes=[]
for line in raw.splitlines():
 match=re.search(r'"([A-Z]+) ([^ ?"]+)(?:[^\"]*)" (\d{3})',line)
 if match:
  method,path,status=match.group(1),match.group(2),int(match.group(3))
  if status>=500:errors.append({'method':method,'path':path,'status':status})
  if method not in ['GET','HEAD','OPTIONS']:writes.append({'method':method,'path':path,'status':status})
exceptions=sum('Traceback (most recent call last)' in x or 'ERROR:' in x for x in raw.splitlines())
print(json.dumps({'api500':errors,'exceptionMarkers':exceptions,'otherBusinessWriteRequests':writes,'boundedToNewContainerLast10Minutes':True}))
