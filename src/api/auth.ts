import request from './base'

export interface LoginParams {
  username: string
  password: string
  captchaCode?: string
  captchaKey?: string
  rememberMe?: boolean
}

export function login(data: LoginParams) {
  return request({
    url: '/api/desktop/auth/login',
    method: 'post',
    data: { ...data, clientType: 'desktop' }
  })
}

export function logout() {
  return request({ url: '/api/desktop/auth/logout', method: 'post' })
}

export function getCaptcha() {
  return request({ url: '/api/desktop/auth/captcha', method: 'get' })
}

export function getCaptchaConfig() {
  return request({ url: '/api/desktop/auth/captcha/config', method: 'get' })
}

export function getUserMenu() {
  return request({ url: '/api/desktop/system/menu/user', method: 'get' })
}

export function getUserPerms() {
  return request({ url: '/api/desktop/system/menu/perms', method: 'get' })
}