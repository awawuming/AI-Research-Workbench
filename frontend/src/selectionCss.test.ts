/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { expect, it } from 'vitest'

// 回归护栏：阅读区必须显式声明 user-select: text。
// 背景：antd 6 给 `.ant-modal.ant-zoom-appear` 设了 user-select: none；Modal 进入动画的状态机
// 一旦没走完（dev 下 StrictMode 双挂载更容易触发），这个类会永久残留，user-select: none 就会
// 继承给整个阅读器，浏览器从此不允许产生任何选区——选字、双击选词全部失效且不自愈。
// jsdom 不加载真实 CSS，所以这里直接读样式源文件断言，防止这行覆盖被误删。
// vitest 的 root 是 frontend 目录，process.cwd() 指向它。
const css = readFileSync(resolve(process.cwd(), 'src/index.css'), 'utf8')

it('keeps the reader selectable so a stuck modal animation cannot disable text selection', () => {
  expect(css).toMatch(/\.reading-original,\s*\.reading-notes\s*\{[^}]*user-select:\s*text/)
})

it('still disables selection in pan mode, where dragging must not create a selection', () => {
  expect(css).toMatch(/\.pan-mode[^{]*\{[^}]*user-select:\s*none/)
})
