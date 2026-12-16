import { readFileSync, writeFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
const source = readFileSync(new URL('./web/app.ts', import.meta.url), 'utf8');
writeFileSync(new URL('./web/app.js', import.meta.url), stripTypeScriptTypes(source, {mode:'strip'}));
console.log('Tenamiyora UI built');
