async page=>{
 const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));const check=(v,m)=>{if(!v)throw Error(m)};
 const now=Date.now(),start=new Date(now-3600000).toISOString(),detected=new Date(now-3540000).toISOString();let logs=[],ws,failAck=true;
 const user={id:1,username:'demo',display_name:'Minh'},tank={id:1,device_id:'tank-demo',name:'Bể phòng khách',open_alerts:1,connectivity:'online',latest:null};
 let incident={id:1,device_id:tank.device_id,alert_type:'temperature',severity:'warning',message:'Nhiệt độ cao hơn khoảng đã đặt.',category:'water',metric:'temperature_c',started_at:start,detected_at:detected,ended_at:null,acknowledged_at:null,threshold_low:22,threshold_high:30,value_at_start:30.2,peak_value:32,seconds_to_acknowledge:null,seconds_to_recovery:null,seconds_action_to_recovery:null};
 await page.routeWebSocket('**/ws*',socket=>{ws=socket;socket.onMessage(m=>{if(m==='ping')socket.send(JSON.stringify({type:'pong'}))})});
 await page.route('**/api/v1/**',async route=>{
  const r=route.request(),p=new URL(r.url()).pathname.replace('/api/v1',''),method=r.method(),reply=(json,status=200)=>route.fulfill({json,status});if(method!=='GET')writes.push(p);
  if(p==='/auth/me')return reply(user);if(p==='/tanks')return reply([tank]);if(p==='/reminders')return reply([]);
  if(p==='/devices/tank-demo/alerts/1/acknowledge'){if(failAck){failAck=false;return reply({detail:'Chưa thể đánh dấu'},503)}incident.acknowledged_at=new Date().toISOString();return reply(incident)}
  if(p==='/devices/tank-demo/alerts/1')return reply({...incident,care_logs:logs});
  if(p==='/devices/tank-demo/alerts')return reply([incident]);
  if(p==='/devices/tank-demo/settings')return reply({values:{temperature_min_c:22,temperature_max_c:30,ph_min:6.5,ph_max:8.5}});
  if(p==='/devices/tank-demo/telemetry/range')return reply(Array.from({length:80},(_,i)=>({measured_at:new Date(now-5000000+i*60000).toISOString(),temperature_c:i>25&&i<35?null:i<55?31+Math.sin(i)*.3:27,ph:7,clarity_pct:99})));
  if(p==='/tanks/1/care-logs'){
   if(method==='POST'){const body=r.postDataJSON();logs.push({...body,id:1,tank_id:1,created_at:new Date().toISOString()});incident.acknowledged_at=new Date().toISOString();return reply(logs[0],201)}return reply(logs);
  }
  if(p==='/tanks/1/care-logs/1'&&method==='DELETE'){logs=[];return route.fulfill({status:204})}
  return reply({detail:'Unexpected '+p},404);
 });
 await page.goto('http://127.0.0.1:4178/?incident-qa='+Date.now()+'#/notifications');
 const notice=page.locator('.shell-notification-list a').first();
 await notice.waitFor();
 check((await notice.innerText()).trim().split(/\s*\n\s*/).join(' ')==='Nhiệt độ cao Bể phòng khách','Expected only title and tank');
 await notice.click();
 await page.getByRole('heading',{name:'Chi tiết sự cố',exact:true}).waitFor();const ack=page.getByRole('button',{name:'Đánh dấu đã xem'});
 await ack.waitFor();
 check(!await page.getByText('Diễn biến',{exact:true}).count(),'Timeline still visible');
 await ack.click();
 await page.getByText('Chưa thể đánh dấu').waitFor();
 check(!await page.locator('.shell-notice').count(),'Failed acknowledgment showed success');
 await ack.click();
 await page.locator('.shell-notice').getByText('Đã xác nhận xem cảnh báo.').waitFor();
 check(!incident.ended_at&&!await ack.count(),'Acknowledgment must not close the incident');
 await page.getByRole('button',{name:'Ghi lại việc đã làm',exact:true}).click();await page.getByRole('combobox',{name:'Việc đã làm'}).selectOption('heater_adjust');await page.getByRole('textbox',{name:'Ghi chú'}).fill('Đã kiểm tra và giảm máy sưởi.');await page.getByRole('button',{name:'Lưu',exact:true}).click();
 await page.getByText('Đã xử lý — đang chờ số đo trở lại bình thường',{exact:true}).waitFor();
 check(!incident.ended_at,'Care log resolved incident');
 const sizes=[];
 for(const theme of ['light','dark']){await page.emulateMedia({colorScheme:theme});for(const [width,height] of [[1366,768],[360,800]]){await page.setViewportSize({width,height});await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));await page.locator('.shell-main').evaluate(e=>{e.scrollTop=0});const s=await page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth}));check(s.scrollWidth<=width,'Horizontal overflow');sizes.push({theme,...s});await page.screenshot({path:`output/playwright/incident-${theme}-${width}.png`,fullPage:true})}}
 incident.ended_at=new Date().toISOString();incident.seconds_action_to_recovery=1200;incident.seconds_to_recovery=3600;ws.send(JSON.stringify({type:'alerts',device_id:tank.device_id,data:[]}));
 await page.getByText('Đã phục hồi',{exact:true}).first().waitFor();await page.getByText('Phục hồi sau 20 phút kể từ việc xử lý đầu tiên.',{exact:true}).waitFor();
 await page.getByRole('button',{name:'Xoá nhật ký Điều chỉnh máy sưởi'}).click();await page.getByRole('button',{name:'Xoá',exact:true}).click();await page.getByText('Chưa có việc chăm sóc được ghi lại.',{exact:true}).waitFor();
 await page.getByRole('link',{name:'Quay lại Thông báo'}).click();
 await page.getByRole('link',{name:'Lịch sử sự cố'}).click();
 await page.locator('.incident-history-list a').first().click();
 await page.getByRole('link',{name:'Quay lại Lịch sử sự cố'}).click();await page.getByRole('combobox',{name:'Trạng thái',exact:true}).waitFor();await page.getByRole('combobox',{name:'Trạng thái',exact:true}).selectOption('closed');
 check(!errors.length,errors.join(';'));return {sizes,checks:['care does not resolve','awareness','websocket recovery','acknowledgment feedback','delete confirmation','history'],runtimeErrors:errors,realBackendWrites:0,writes:writes.length};
}
