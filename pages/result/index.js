Page({
  data: {
    message: '',
    mode: '',
    fallbackReason: '',
    modelInfo: null,
    faceCount: 0,
    faceInfo: null,
    features: null,
    advice: null,
    sceneAdvice: null,
    tips: []
  },

  onLoad(options) {
    try {
      let payload = wx.getStorageSync('lastAnalyzeResult')
      if (!payload && options.payload) {
        payload = JSON.parse(decodeURIComponent(options.payload || '{}'))
      }
      if (!payload) {
        wx.showToast({ title: '暂无分析结果', icon: 'none' })
        return
      }

      this.setData({
        message: payload.message || '分析完成',
        mode: payload.mode || '',
        fallbackReason: payload.fallbackReason || '',
        modelInfo: payload.modelInfo || null,
        faceCount: payload.faceCount || 0,
        faceInfo: {
          faceShape: payload.faceShape || '未识别',
          skinTone: payload.skinTone || '未识别',
          quality: payload.quality || 'unknown'
        },
        features: payload.features || null,
        advice: payload.makeupAdvice || null,
        sceneAdvice: payload.sceneAdvice || null,
        tips: payload.tips || []
      })
    } catch (error) {
      console.error('result payload parse error:', error)
      wx.showToast({ title: '结果加载失败', icon: 'none' })
    }
  },

  goBack() {
    wx.navigateBack()
  },

  goHome() {
    wx.reLaunch({ url: '/pages/index/index' })
  }
})
