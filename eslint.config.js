import eslint from "@eslint/js"
import ts from "typescript-eslint"
export default ts.config({ignores:["dist"]},eslint.configs.recommended,...ts.configs.recommended,{rules:{"@typescript-eslint/no-explicit-any":"error","@typescript-eslint/no-unused-vars":["error",{"argsIgnorePattern":"^_"}]}})
