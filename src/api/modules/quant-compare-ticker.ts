/**
 * 深度对比 API
 * 后端: DeepCompareController (/quant/compare-ticker)
 */
import request from '../base'

export const compareTickers = (thscodes: string[]) =>
  request.post('/quant/compare-ticker/compare', thscodes)