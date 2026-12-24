const fs=require('node:fs'),assert=require('node:assert/strict');
const document={getElementById:()=>({children:[]})};
const script=fs.readFileSync('docs/index.html','utf8').split('<script>')[1].split('</script>')[0];
const calls=[],responses=[];
async function fetch(url){
 calls.push(new URL(url));
 const body=responses.shift();
 return {ok:body!==429,status:body===429?429:200,json:async()=>body};
}
eval(script+`
(async()=>{
 const a={title:'Seed germination',year:'2024',pmid:'123',doi:'10.1234/a',src:pub,authors:[]};
 const b={...a,title:'Other',pmid:'234',doi:'',src:pm};
 assert(titleMatch('Solid-state analysis','solid state'));
 assert(!titleMatch('Seedling growth','seed'));
 assert.deepEqual(selectRows([b,a],'"seed germination"','',false),[a,b]);
 assert.deepEqual(selectRows([b,a],'seed germination','2023',true),[a]);
 assert.deepEqual(selectRows([a],'seed','2025',false),[]);
 assert.deepEqual(selectRows([b,a],'seed[Title]','',false),[b,a]);
 const merged=merge([[a,b],[{...a,doi:'',src:pm},{...a,pmid:'',src:cr}]],2);
 assert.equal(merged.length,2);
 assert.equal(merged[0].src,'PubMed · Europe PMC · Crossref');
 for(const format of ['CSV','RIS','BibTeX'])assert(output(format,[a]).includes('123'));
 responses.push({esearchresult:{idlist:['123']}},{result:{123:{title:a.title,pubdate:'2024 Jan',articleids:[{idtype:'doi',value:'10.1234/A'}]}}});
 const rows=await lookup(pub,'seed germination','2020',5,true);
 assert.equal(rows[0].doi,a.doi);
 assert.equal(rows[0].url,'https://pubmed.ncbi.nlm.nih.gov/123/');
 assert.equal(calls[0].searchParams.get('term'),'seed[Title] AND germination[Title]');
 assert.equal(calls[0].searchParams.get('mindate'),'2020');
 assert.equal(calls[1].searchParams.get('id'),'123');
 responses.push({esearchresult:{idlist:[]}});
 assert.deepEqual(await pubmed('test','',5,false),[]);
 assert.equal(calls.length,3);
 responses.push({esearchresult:{idlist:[],errorlist:{fieldsnotfound:['oops']}}},429);
 await assert.rejects(pubmed('test[oops]','',5,false),/识别/);
 await assert.rejects(pubmed('test','',5,false),/受限/);
 console.log('PubMed tests passed');
})().catch(e=>{console.error(e);process.exitCode=1})
`);
