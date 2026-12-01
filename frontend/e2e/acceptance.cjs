const http=require('http'),fs=require('fs'),path=require('path');
const {chromium:pw}=require('playwright');
const root=path.resolve(__dirname,'../..'), dist=path.join(root,'frontend/dist');
const base=process.env.ARW_ARTIFACTS_DIR || path.join(root,'.artifacts/browser');fs.mkdirSync(base,{recursive:true});
const webPort=Number(process.env.ARW_BROWSER_WEB_PORT), apiPort=Number(process.env.ARW_BROWSER_API_PORT), embeddingPort=Number(process.env.ARW_BROWSER_EMBEDDING_PORT);
function read(req){return new Promise(resolve=>{let b='';req.on('data',v=>b+=v);req.on('end',()=>resolve(b))})}
const web=http.createServer(async(req,res)=>{
 if(req.url.startsWith('/api/')){const upstream=http.request({host:'127.0.0.1',port:apiPort,path:req.url,method:req.method,headers:req.headers},r=>{res.writeHead(r.statusCode,r.headers);r.pipe(res)});upstream.on('error',e=>{res.writeHead(502);res.end(String(e))});req.pipe(upstream);return}
 if(req.url==='/llm/v1/chat/completions'){await read(req);res.writeHead(200,{'content-type':'text/event-stream'});res.write('data: '+JSON.stringify({id:'mock',object:'chat.completion.chunk',created:0,model:'mock-review',choices:[{index:0,delta:{content:'这段原文讨论注意力与检索方法 [1]。这是基于所给片段的解释。'},finish_reason:null}]})+'\n\n');res.end('data: [DONE]\n\n');return}
 let file=path.join(dist,new URL(req.url,'http://localhost').pathname);if(!fs.existsSync(file)||fs.statSync(file).isDirectory())file=path.join(dist,'index.html');
 res.setHeader('Content-Type',file.endsWith('.mjs')||file.endsWith('.js')?'application/javascript':file.endsWith('.css')?'text/css':file.endsWith('.png')?'image/png':'text/html');fs.createReadStream(file).pipe(res);
});
const ollama=http.createServer(async(req,res)=>{
 res.setHeader('content-type','application/json');
 if(req.url==='/api/tags'){res.end(JSON.stringify({models:[{name:'bge-m3'},{name:'local-optional'}]}));return}
 if(req.url==='/v1/embeddings'){const body=JSON.parse(await read(req));const items=Array.isArray(body.input)?body.input:[body.input];res.end(JSON.stringify({object:'list',model:'bge-m3',data:items.map((_,i)=>({object:'embedding',index:i,embedding:[1,...Array(1023).fill(0)]})),usage:{prompt_tokens:1,total_tokens:1}}));return}
 res.writeHead(404);res.end('{}');
});
(async()=>{
 await Promise.all([new Promise(r=>web.listen(webPort,'127.0.0.1',r)),new Promise(r=>ollama.listen(embeddingPort,'127.0.0.1',r))]);
 let options={headless:true};
 if(process.env.ARW_CHROMIUM_MODULE){const {default:chromium}=await import(process.env.ARW_CHROMIUM_MODULE);options={...options,executablePath:await chromium.executablePath(),args:chromium.args}}
 else if(process.env.ARW_BROWSER_EXECUTABLE)options.executablePath=process.env.ARW_BROWSER_EXECUTABLE;
 const browser=await pw.launch(options);
 const page=await browser.newPage({viewport:{width:1680,height:1050},deviceScaleFactor:1});
 const errors=[];page.on('pageerror',e=>errors.push(String(e)));
 try{
  await page.goto(`http://127.0.0.1:${webPort}`);
  await page.getByText('Source Research Paper',{exact:true}).first().click();
  await page.getByRole('button',{name:'阅读原文',exact:true}).click();
  await page.locator('.reading-original .textLayer span').first().waitFor();
  const select=async()=>{
   await page.locator('.reading-original .textLayer').evaluate(layer=>{const span=[...layer.querySelectorAll('span')].find(s=>s.textContent.includes('Quilting delta'));if(!span)throw Error('source text not rendered');const r=document.createRange();r.selectNodeContents(span);const s=window.getSelection();s.removeAllRanges();s.addRange(r);span.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}))});
   await page.getByRole('toolbar',{name:'选中文字操作'}).waitFor();
  };
  await select();await page.getByRole('button',{name:'加笔记',exact:true}).click();
  await page.getByRole('textbox',{name:'新批注'}).fill('Browser acceptance note');
  await page.getByRole('button',{name:'保存笔记',exact:true}).click();
  await page.getByText('Browser acceptance note',{exact:true}).waitFor();
  console.log('PASS native PDF selection -> persisted annotation');
  await page.getByRole('button',{name:'查看引用 [1]',exact:true}).click();
  await page.locator('.reading-notes canvas').first().waitFor();
  await page.getByRole('button',{name:'定位首条候选',exact:true}).click();
  await page.locator('.reading-notes .evidence-mark').first().waitFor();
  await page.getByRole('button',{name:'返回原引用位置'}).click();
  console.log('PASS citation -> matching PDF -> passage highlight -> return');
  await page.screenshot({path:base+'/release-desktop.png',fullPage:true});
  await page.getByRole('button',{name:'双 AI 设置',exact:true}).click();
  const settings=page.getByRole('dialog').filter({has:page.getByText('双 AI 分工与分析 API',{exact:true})});
  await settings.getByRole('switch').first().click();
  await settings.getByLabel('服务提供方').click();
  await page.getByRole('option',{name:'通用兼容 API',exact:true}).click();
  await settings.getByLabel('API 根地址').fill(`http://127.0.0.1:${webPort}/llm/v1`);
  await settings.getByLabel('模型名称').fill('mock-review');
  await settings.getByLabel(/API Key/).fill('local-fake-acceptance-key');
  await settings.getByRole('button',{name:'保存设置',exact:true}).click();
  await settings.getByText(/设置已保存/).waitFor();
  await settings.locator('.ant-modal-close').click();
  await select();await page.getByRole('button',{name:/解\s*释/}).click();
  await page.getByRole('button',{name:'开始分析',exact:true}).click();
  await page.getByText('引用编号有效 · 内容需核对',{exact:true}).waitFor();
  if(!(await page.locator('.analysis-answer').textContent()).includes('[1]'))throw Error('missing referenced answer');
  console.log('PASS backend-only settings -> OpenAI-compatible HTTP/SSE -> persisted cited analysis');
  const picker=page.getByRole('combobox',{name:'打开库内论文'});
  await picker.fill('Third');await page.getByRole('option',{name:'Third Vision Paper',exact:true}).click();
  await page.getByRole('button',{name:'固定并排',exact:true}).click();
  await page.locator('.pinned-paper canvas').waitFor();
  await page.screenshot({path:base+'/release-three-papers.png',fullPage:true});
  await page.setViewportSize({width:900,height:950});
  await page.screenshot({path:base+'/release-tablet.png',fullPage:true});
  console.log('PASS three-paper workspace and responsive viewport');
  if(errors.length)throw Error(errors.join('\n'));
  console.log('BROWSER CHECKS PASSED');
 }catch(e){await page.screenshot({path:base+'/release-failure.png',fullPage:true});throw e}
 finally{await browser.close();web.close();ollama.close()}
})().catch(e=>{console.error(String(e));process.exitCode=1;web.close();ollama.close()});
