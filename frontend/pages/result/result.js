const app = getApp()

Page({
  data: {
    imagePath: '',
    hasFace: false,
    displaySteps: [],
    aiSourceText: '基础规则参考',
    aiSourceClass: 'local',
    result: {
      id: '',
      createdAt: '',
      scenarioName: '日常通勤',
      styleName: '清透自然',
      summary: '暂无总结',
      keywords: [],
      makeupStyle: '自然清透妆',
      faceShape: '未知',
      skinTone: '未知',
      quality: '暂无结果',
      baseMakeup: '',
      eyeMakeup: '',
      blush: '',
      lip: '',
      hairAdvice: '',
      sceneAdvice: '',
      makeupGoal: '',
      suitabilityReason: '',
      toolKit: [],
      routineSteps: [],
      avoidList: [],
      touchUpAdvice: '',
      steps: [],
      tips: [],
      llmError: '',
      advice: [],
      detection: {}
    }
  },

  onLoad() {
    const result = wx.getStorageSync('zhisu_result') || this.data.result
    const imagePath = wx.getStorageSync('zhisu_image') || ''
    const faceCount = result && result.detection && result.detection.faceCount ? Number(result.detection.faceCount) : 0
    const displaySteps = this.getDisplaySteps(result)

    this.setData({
      result,
      aiSourceText: result.llmUsed ? '千问 AI 生成' : '基础规则参考',
      aiSourceClass: result.llmUsed ? 'ai' : 'local',
      imagePath,
      displaySteps,
      hasFace: faceCount > 0
    })
    this.saveToHistory(result, imagePath)
  },

  getDisplaySteps(result) {
    const steps = result && result.steps && result.steps.length ? result.steps : (result && result.advice ? result.advice : [])
    if (steps && steps.length) return steps.slice(0, 6)
    return [
      '做好基础保湿，让底妆更服帖。',
      '使用轻薄底妆均匀肤色，保留自然质感。',
      '眼妆保持干净，适当加强眼尾层次。',
      '选择低饱和腮红和自然唇色，提升气色。'
    ]
  },

  saveToHistory(result, imagePath) {
    if (!result || !result.id) return
    const key = app.globalData.historyKey
    const oldList = wx.getStorageSync(key) || []
    const exists = oldList.some((item) => item.id === result.id)
    if (exists) return

    const record = {
      id: result.id,
      createdAt: result.createdAt || '',
      scenarioName: result.scenarioName || '日常通勤',
      styleName: result.styleName || '清透自然',
      imagePath,
      makeupStyle: result.makeupStyle || '',
      summary: result.summary || '',
      keywords: result.keywords || [],
      faceShape: result.faceShape || '未知',
      quality: result.quality || '',
      llmUsed: result.llmUsed ? true : false,
      profileName: result.profileName || '',
      makeupGoal: result.makeupGoal || '',
      routineSteps: result.routineSteps || [],
      faceCount: result.detection && result.detection.faceCount ? result.detection.faceCount : 0,
      result
    }
    const nextList = [record].concat(oldList).slice(0, 20)
    wx.setStorageSync(key, nextList)
  },

  backFace() {
    wx.switchTab({ url: '/pages/makeup/makeup' })
  },

  goHistory() {
    wx.navigateTo({ url: '/pages/history/history' })
  },

  backHome() {
    wx.switchTab({ url: '/pages/index/index' })
  },

  submitFeedback(e) {
    const action = e.currentTarget.dataset.action || 'save'
    const result = this.data.result || {}
    wx.request({
      url: app.globalData.apiBaseUrl + '/api/feedback',
      method: 'POST',
      data: {
        userId: wx.getStorageSync(app.globalData.userIdKey),
        module: 'makeup',
        resultId: result.id || '',
        action,
        scene: result.scenarioName || '',
        style: result.styleName || '',
        source: result.source || ''
      },
      complete: () => wx.showToast({ title: '已记录反馈', icon: 'success' })
    })
  },

  copySummary() {
    const result = this.data.result || {}
    const text = [
      '智塑妆造方案',
      '风格：' + (result.makeupStyle || ''),
      '场景：' + (result.scenarioName || ''),
      '总结：' + (result.summary || ''),
      '底妆：' + (result.baseMakeup || ''),
      '眼妆：' + (result.eyeMakeup || ''),
      '唇妆：' + (result.lip || ''),
      '执行目标：' + (result.makeupGoal || ''),
      '补妆建议：' + (result.touchUpAdvice || '')
    ].filter(Boolean).join('\n')
    wx.setClipboardData({
      data: text,
      success: () => wx.showToast({ title: '已复制方案', icon: 'success' })
    })
  }
})
