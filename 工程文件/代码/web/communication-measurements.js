/* Analysis views share the captured samples, clock, cursors and plot scales. */
window.CommunicationBench=(()=>{
  'use strict';
  const tools=[
    ['modulation','📡','调制分析仪'],['channel','🌊','信道分析仪'],['sync','🕒','同步分析仪'],
    ['noise','🐚','噪声分析仪'],['logic','🔢','逻辑分析仪'],['filter','📐','滤波器分析仪']
  ];
  const controls=select=>({
    channel:select('ChannelPlot','显示',{impulse:'冲激响应',gain:'幅频响应',phase:'相频响应',power:'功率时延谱'}),
    sync:select('SyncPlot','跟踪',{score:'锁定程度',timing:'相对定时误差',frequency:'载波频差',phase:'相位误差'}),
    noise:select('NoisePlot','显示',{pdf:'概率密度与拟合',acf:'自相关'}),
    filter:select('FilterPlot','显示',{gain:'幅频响应',phase:'相频响应',delay:'群时延',poles:'零极点图'})
  });
  const extras=(input,select)=>({
    channel:'<div class="ci-options">'+input('Taps','拟合抽头数',16,1,32,1)+'<button id="ciFit" type="button">重新估计</button></div>',
    logic:'<div class="ci-options">'+input('Threshold','门限',.5,-1e9,1e9)+input('Baud','波特率  0 随符号',0,0,1e12)+
      select('Parity','校验',{none:'8N1',even:'8E1',odd:'8O1'})+'<button id="ciDecode" type="button">解码 UART</button></div>'+
      '<details><summary>帧起止位置与字节</summary><div id="ciFrames"></div></details>',
    filter:'<div class="ci-options"><label>分子 b<input id="ciNumerator" type="text" maxlength="512" value="0.25 0.5 0.25"></label>'+
      '<label>分母 a<input id="ciDenominator" type="text" maxlength="512" value="1"></label>'+
      '<button type="button" id="ciFromChannel">取实部抽头</button><button type="button" id="ciResponse">计算响应</button></div>'+
      '<p>系数按延迟递增排列，以空格分隔。FIR 的分母填 1。</p>'
  });
  function settings($){
    const coefficients=name=>$(name).value.trim().split(/[\s,，]+/).map(Number);
    return {analysis:{threshold:$('Threshold').valueAsNumber,baud:$('Baud').valueAsNumber,
      parity:$('Parity').value,taps:$('Taps').valueAsNumber,num:coefficients('Numerator'),den:coefficients('Denominator')}};
  }
  function plots({$,graph,range,fmt,info,pct,colors,formats,snap,time,timeUnit,link}) {
    const frequency=()=>snap().sample_rate?'Hz':'周 / 点';
    function plotResponse(key,d,mode){
      const [list,unit]={gain:[d.gain_db,'增益 / dB'],phase:[d.phase_deg,'相位 / °'],delay:[d.delay,'群时延 / 点']}[mode];
      const view=graph(key,[0,d.hz.at(-1)],range(list),frequency(),unit);
      view.path(d.hz,list);
    }
    function modulation(){
      const m=snap().modulation;
      const size=Math.max(1.2,...m.i.map(Math.abs),...m.q.map(Math.abs))*1.1;
      const aspect=Math.max(1,($('Plot-modulation').clientWidth-79)/($('Plot-modulation').clientHeight-52));
      const view=graph('modulation',[-size*aspect,size*aspect],[-size,size],'校正后 I','Q');
      m.i.forEach((v,i)=>view.dot(v,m.q[i],2,'#008477a6'));
      info('modulation','最接近 '+formats[m.kind]+'   拟合残差 '+pct(m.rms_error)+'   '+m.count+' 个符号\n'+
        (m.estimated?'边沿估计 ':'采样设置 ')+fmt(m.baud,snap().sample_rate?' Baud':' 符号 / 点')+
        '   '+m.sps+' 点 / 符号   频偏 '+fmt(m.frequency,' '+frequency())+'   相偏 '+fmt(m.phase_deg,'°')+
        '   '+(m.aided?'B 路辅助':'盲估计  相位按星座对称周期折算'));
    }
    function channel(){
      const d=snap().channel, mode=$('ChannelPlot').value;
      if(mode==='power'||mode==='impulse'){
        const power=mode==='power';
        const view=graph('channel',[-.5,d.i.length-.5],range([0,...(power?d.power:d.i.concat(d.q))]),'时延 / 点',power?'功率':'实部  虚部');
        for(const [k,row] of (power?[d.power]:[d.i,d.q]).entries())row.forEach((v,i)=>{
          const t=i+(power?0:k?.09:-.09);
          view.path([t,t],[0,v],colors[k],2);
          view.dot(t,v,3,colors[k]);
        });
      }else plotResponse('channel',d,mode);
      const unit=snap().sample_rate?' s':' 点';
      info('channel','B → A  最小二乘估计   峰值抽头 '+d.peak+'   有效秩 '+d.rank+' / '+d.i.length+
        '\n平均时延 '+fmt(d.mean_delay,unit)+'   RMS 时延扩展 '+fmt(d.rms_delay,unit)+
        (mode==='impulse'?'    蓝 实部   绿 虚部':''));
    }
    function sync(){
      const d=snap().sync, mode=$('SyncPlot').value;
      const v=d[mode], bounds=mode==='score'?[0,1.08]:range(v);
      const label={timing:'采样点',phase:'相位 / °',frequency:frequency(),score:'归一化相关峰'}[mode];
      const view=graph('sync',[time(0),time(snap().count-1)],bounds,timeUnit(),label);
      const x=d.samples.map(time);
      if(mode==='score')view.path([time(0),time(snap().count-1)],[.7,.7],colors[2]);
      view.path(x,v);
      v.forEach((y,i)=>view.dot(x[i],y,2.5,d.locked[i]?colors[1]:'#cc4e39'));
      link('sync',view);
      info('sync','A 对 B  每 '+d.step+' 点估计一次  相关峰 ≥ 0.7 计为锁定   锁定占比 '+pct(d.lock_ratio)+
        '\n首次锁定窗口中心 '+(d.acquisition==null?'—':fmt(time(d.acquisition)))+
        '   失锁 '+d.losses.length+' 次'+(d.losses.length?'   首次失锁中心 '+fmt(time(d.losses[0])):'')+'   '+timeUnit());
    }
    function noise(){
      const d=snap().noise, mode=$('NoisePlot').value;
      if(mode==='pdf'){
        const view=graph('noise',[d.center[0],d.center.at(-1)],[0,Math.max(...d.density,...d.gauss,...d.laplace)*1.06],'幅度','概率密度');
        d.density.forEach((v,i)=>{
          const w=(view.x1-view.x0)/d.center.length;
          view.c.fillStyle='#2777a957';view.c.fillRect(view.x(d.center[i])-w/2,view.y(v),w-1,view.y1-view.y(v));
        });
        view.path(d.center,d.gauss,colors[1],2);view.path(d.center,d.laplace,colors[2],2);
      }else{
        graph('noise',[0,d.acf.length-1],[-1,1.05],'时延 / 点','归一化自相关').path(null,d.acf);
      }
      info('noise',(d.reference?'I 路残差 A − B':'A 路 I 分量')+'   均值 '+fmt(d.mean)+'   标准差 '+fmt(d.sigma)+'   去均值功率 '+fmt(d.power)+
        '\n最大似然拟合 '+(d.best==='gaussian'?'高斯':'拉普拉斯')+(mode==='pdf'?'    蓝 直方图   绿 高斯   橙 拉普拉斯':''));
    }
    function logic(){
      const data=snap(), d=data.logic;
      const view=graph('logic',[time(0),time(data.count-1)],[-.2,d.levels.length+1],timeUnit(),'逻辑电平');
      for(const [k,row] of d.levels.entries()){
        const x=[],y=[],base=d.levels.length-1-k;
        row.forEach((v,i)=>{
          if(i && v!==row[i-1]){x.push(time(i));y.push(base+row[i-1]*.7);}
          x.push(time(i));y.push(base+v*.7);
        });
        view.path(x,y,colors[k],1.8);
      }
      const hex=f=>f.value.toString(16).toUpperCase().padStart(2,'0');
      let last=-Infinity;
      for(const f of d.frames){
        const x=view.x(time(f.start));
        if(x-last<22)continue;
        view.c.fillStyle=f.stop&&f.parity?'#14546d':'#bd4b26';view.c.textAlign='left';
        view.c.fillText(hex(f),x,view.y0+14);last=x;
      }
      link('logic',view);
      const bad=d.frames.filter(f=>!f.parity||!f.stop).length;
      info('logic','边沿数  '+d.edges.map((v,k)=>'ABCD'[k]+' '+v).join('   ')+'\nA 路 UART '+fmt(d.baud,data.sample_rate?' Baud':' 位 / 点')+
        '    '+d.frames.length+' 帧    '+bad+' 异常    '+d.frames.slice(0,16).map(hex).join(' '));
      $('Frames').innerHTML=d.frames.length?'<table><tr><th>起点</th><th>停止位中心</th><th>字节</th><th>状态</th></tr>'+
        d.frames.map(f=>'<tr><td>'+String(data.offset+f.start)+'</td><td>'+String(data.offset+f.end)+'</td><td>'+hex(f)+'</td><td>'+
          (f.parity?(f.stop?'通过':'停止位异常'):'校验异常')+'</td></tr>').join('')+'</table>':'请核对 A 路电平、波特率与完整起始位。';
    }
    function filter(){
      const d=snap().filter,mode=$('FilterPlot').value;
      if(mode==='poles'){
        const radius=1.14*Math.max(1,...d.poles.concat(d.zeros).map(z=>Math.hypot(...z)));
        const aspect=Math.max(1,($('Plot-filter').clientWidth-79)/($('Plot-filter').clientHeight-52));
        const v=graph('filter',[-radius*aspect,radius*aspect],[-radius,radius],'实轴','虚轴');
        const c=v.c;
        c.beginPath();c.strokeStyle='#5287ad';c.ellipse(v.x(0),v.y(0),v.x(1)-v.x(0),v.y(0)-v.y(1),0,0,2*Math.PI);c.stroke();
        c.lineWidth=2;
        for(const [x,y] of d.zeros){c.beginPath();c.strokeStyle=colors[1];c.arc(v.x(x),v.y(y),5,0,2*Math.PI);c.stroke();}
        for(const [x,y] of d.poles){
          const a=v.x(x),b=v.y(y);
          c.beginPath();c.strokeStyle=colors[2];c.moveTo(a-4,b-4);c.lineTo(a+4,b+4);c.moveTo(a-4,b+4);c.lineTo(a+4,b-4);c.stroke();
        }
      }else plotResponse('filter',d,mode);
      info('filter','直流增益 '+fmt(d.gain_db[0],' dB')+'   峰值 '+fmt(Math.max(...d.gain_db),' dB')+
        '    '+d.zeros.length+' 个零点 ○    '+d.poles.length+' 个极点 ×    '+(d.stable?'极点均在单位圆内':'含单位圆上或圆外极点'));
    }
    return {modulation,channel,sync,noise,logic,filter};
  }
  return {tools,controls,extras,settings,plots};
})();