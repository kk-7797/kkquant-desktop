import { describe, expect, it } from 'vitest'
import { getFilenameFromResponse } from './download'

describe('getFilenameFromResponse 文件名提取', () => {
  it('从 filename= 提取文件名', () => {
    const res = { headers: { 'content-disposition': 'attachment; filename=report.xlsx' } }
    expect(getFilenameFromResponse(res)).toBe('report.xlsx')
  })

  it('filename*=UTF-8 编码文件名解码并去引号', () => {
    const res = { headers: { 'Content-Disposition': "attachment; filename*=UTF-8''%E6%8A%A5%E8%A1%A8.xlsx" } }
    expect(getFilenameFromResponse(res)).toBe('报表.xlsx')
  })

  it('去除文件名两侧引号', () => {
    const res = { headers: { 'content-disposition': 'attachment; filename="data.csv"' } }
    expect(getFilenameFromResponse(res)).toBe('data.csv')
  })

  it('无响应头或无 disposition 返回 undefined', () => {
    expect(getFilenameFromResponse({ headers: {} })).toBeUndefined()
    expect(getFilenameFromResponse({})).toBeUndefined()
  })
})
