const app = getApp()

Page({
  data: {
    activeScene: 'daily',
    learnCards: [],
    backendStatus: '未检测',
    backendStatusClass: 'gray',
    backendDetail: '请先启动后端，再点击检测。',
    modelDetail: '暂未检测',
    currentProfile: 'campus',
    currentProfileName: '校园成长',
    profileOptions: [
      { value: 'campus', name: '校园成长', desc: '上课、拍照、社团、答辩等场景' },
      { value: 'workplace', name: '职场通勤', desc: '实习、面试、通勤、正式沟通' },
      { value: 'social', name: '社交约会', desc: '朋友聚会、轻约会、轻社交' },
      { value: 'formal', name: '正式展示', desc: '汇报、证件照、答辩展示' },
      { value: 'general', name: '日常生活', desc: '自然、舒适、好执行的日常方案' }
    ]
  },

  onLoad() {
    const saved = wx.getStorageSync(app.globalData.profileKey) || { value: 'campus', name: '校园成长' }
    this.setData({ currentProfile: saved.value || 'campus', currentProfileName: saved.name || '校园成长' })
    this.refreshLearnCards()
    this.ensureUserId()
  },

  ensureUserId() {
    let userId = wx.getStorageSync(app.globalData.userIdKey)
    if (!userId) {
      userId = 'u-' + Date.now() + '-' + Math.floor(Math.random() * 10000)
      wx.setStorageSync(app.globalData.userIdKey, userId)
    }
  },

  selectProfile(e) {
    const value = e.currentTarget.dataset.value
    const target = this.data.profileOptions.find(item => item.value === value) || this.data.profileOptions[0]
    wx.setStorageSync(app.globalData.profileKey, { value: target.value, name: target.name })
    this.setData({ currentProfile: target.value, currentProfileName: target.name })
    wx.showToast({ title: '已切换为' + target.name, icon: 'none' })
    wx.request({
      url: app.globalData.apiBaseUrl + '/api/profile',
      method: 'POST',
      data: { userId: wx.getStorageSync(app.globalData.userIdKey), profile: target.value },
      fail: () => {}
    })
  },

  refreshLearnCards() {
    const daily = [
      { title: '校园日常妆', desc: '清透自然，适合上课与通勤', badge: '5分钟快妆', color: 'pink', target: 'makeup' },
      { title: '面试干练妆', desc: '妆面克制，突出精神感', badge: '利落专业', color: 'blue', target: 'makeup' },
      { title: '日常穿搭公式', desc: '低饱和配色，干净不费力', badge: '通勤穿搭', color: 'mint', target: 'outfit' },
      { title: '健康审美提醒', desc: '形象是表达，不是评判标准', badge: '自信表达', color: 'gold', target: 'care' }
    ]
    const date = [
      { title: '轻约会氛围妆', desc: '柔和亲和，增强气色', badge: '温柔氛围', color: 'pink', target: 'makeup' },
      { title: '约会穿搭建议', desc: '场景适配，舒适自然', badge: '场景搭配', color: 'mint', target: 'outfit' },
      { title: '方案预览', desc: '妆造与穿搭组合展示', badge: 'AR预览', color: 'blue', target: 'ar' },
      { title: '社交自信提示', desc: '把注意力放在表达与互动', badge: '心理关怀', color: 'gold', target: 'care' }
    ]
    this.setData({ learnCards: this.data.activeScene === 'daily' ? daily : date })
  },

  switchScene(e) {
    this.setData({ activeScene: e.currentTarget.dataset.value }, () => this.refreshLearnCards())
  },

  goModule(e) {
    const target = e.currentTarget.dataset.target
    this.openTarget(target)
  },

  openLearn(e) {
    this.openTarget(e.currentTarget.dataset.target)
  },

  openTarget(target) {
    const map = {
      makeup: '/pages/makeup/makeup',
      outfit: '/pages/outfit/outfit',
      ar: '/pages/ar-preview/ar-preview',
      care: '/pages/care/care'
    }
    wx.switchTab({ url: map[target] || '/pages/makeup/makeup' })
  },

  checkBackend() {
    const baseUrl = app.globalData.apiBaseUrl
    this.setData({ backendStatus: '检测中', backendStatusClass: 'blue', backendDetail: '正在请求 /api/health ...' })
    wx.request({
      url: baseUrl + '/api/health',
      method: 'GET',
      timeout: 8000,
      success: (res) => {
        if (res.statusCode === 200 && res.data && res.data.success) {
          this.setData({
            backendStatus: '已连接',
            backendStatusClass: 'green',
            backendDetail: '版本：' + (res.data.version || 'unknown') + '，OpenCV：' + (res.data.opencvVersion || 'unknown')
          })
        } else {
          this.setData({ backendStatus: '返回异常', backendStatusClass: 'orange', backendDetail: '状态码：' + res.statusCode })
        }
      },
      fail: () => {
        this.setData({ backendStatus: '未连接', backendStatusClass: 'red', backendDetail: '请确认后端已启动，并勾选“不校验合法域名”。' })
      }
    })
  },

  checkModel() {
    const baseUrl = app.globalData.apiBaseUrl
    this.setData({ modelDetail: '正在请求 /api/model-status ...' })
    wx.request({
      url: baseUrl + '/api/model-status',
      method: 'GET',
      timeout: 8000,
      success: (res) => {
        if (res.statusCode === 200 && res.data && res.data.success) {
          this.setData({ modelDetail: (res.data.model || 'unknown') + '；' + (res.data.message || '') })
        } else {
          this.setData({ modelDetail: '模型状态接口返回异常。' })
        }
      },
      fail: () => {
        this.setData({ modelDetail: '请求失败，请先确认后端已启动。' })
      }
    })
  }
})
