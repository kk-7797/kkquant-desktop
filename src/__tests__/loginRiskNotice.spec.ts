/**
 * 登录页风险提示（2026-12-08）：
 * 登录卡必须常驻“回测≠实盘”的风险提示，且详情走只读弹窗复用首启条款，
 * 不能另写一份文案，也不能在重读时要求抄写确认。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

import { DISCLAIMER_PARAGRAPHS, splitEmphasis } from '@/config/legal'

const root = resolve(__dirname, '../..')
const read = (path: string) => readFileSync(resolve(root, path), 'utf8')

describe('登录页风险提示', () => {
    it('登录卡常驻风险提示与查看入口', () => {
        const login = read('src/views/Login.vue')
        expect(login).toContain('风险提示：回测与历史收益不代表未来表现')
        // 模板换行会在中文标点后塞进空格，正文必须一字连写
        expect(login).toContain('本金损失风险，是否交易')
        expect(login).toContain('查看完整《风险提示与免责声明》')
        expect(login).toContain('RiskDisclosureDialog')
    })

    it('模式选择页也有同一条提示与同一个只读入口', () => {
        const entry = read('src/views/LoginEntry.vue')
        expect(entry).toContain('风险提示：回测与历史收益不代表未来表现')
        expect(entry).toContain('查看完整《风险提示与免责声明》')
        expect(entry).toContain('RiskDisclosureDialog')
    })

    it('服务器设置写清本端端口，并挡住别的端口的误填', () => {
        const login = read('src/views/Login.vue')
        expect(login).toContain('默认 http://localhost:9999')
        expect(login).toContain('行情端 8787')
        expect(login).toContain('交易端 17800')
    })

    it('只读弹窗复用首启条款，不再要求确认或退出', () => {
        const dialog = read('src/components/legal/RiskDisclosureDialog.vue')
        // 只看模板：注释里说明“不能再出现不同意退出”是合法的
        const template = dialog.slice(0, dialog.indexOf('<script'))
        expect(dialog).toContain('DISCLAIMER_PARAGRAPHS')
        expect(dialog).not.toContain('DISCLAIMER_PHRASE')
        expect(template).not.toContain('el-checkbox')
        expect(template).not.toContain('不同意')
        expect(template).toContain('我已了解')
    })

    it('强调片段解析后不残留 ** 标记', () => {
        const segs = splitEmphasis('回测**不等于实盘**收益')
        expect(segs.map((s) => s.text).join('')).toBe('回测不等于实盘收益')
        expect(segs.filter((s) => s.strong).map((s) => s.text)).toEqual(['不等于实盘'])
    })

    it('条款正文的关键限制用强调标出', () => {
        const strongTexts = DISCLAIMER_PARAGRAPHS.flatMap((p) =>
            splitEmphasis(p)
                .filter((s) => s.strong)
                .map((s) => s.text),
        )
        expect(strongTexts).toContain('历史收益不代表未来表现')
        expect(strongTexts).toContain('研究与回测工具')
    })
})
