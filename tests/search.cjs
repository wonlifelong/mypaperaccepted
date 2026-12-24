const fs=require('node:fs'),assert=require('node:assert/strict');
const document={getElementById:()=>({children:[]})};
const script=fs.readFileSync('docs/index.html','utf8').split('<script>')[1].split('</script>')[0];
eval(script+`
assert(relevant('福建（建瓯）赤皮青冈种子雨特征','赤皮青冈 种子'));
assert(!relevant('黄毛青冈复合群','赤皮青冈'));
assert(!relevant('冈底斯铜矿','赤皮青冈'));
assert(!relevant('赤皮青冈造林','赤皮青冈 种子'));
assert(relevant('水稻种子的萌发','种子 AND 萌发'));
assert(!relevant('水稻种子的萌发','种子萌发'));
assert(!chinese('oak germination'));
`);
