const app = getApp()

Page({
  data: {
    imagePath: '',
    loading: false,
    checking: false,
    uploadProgress: 0,
    modelStatus: null,
    backendOk: false
  },

  onLoad() {
    this.checkBackendStatus()
  },

  checkBackendStatus() {
    this.setData({ checking: true })
    wx.request({
      url: `${app.globalData.apiBaseUrl}/api/model-status`,
      method: 'GET',
      timeout: 8000,
      success: (res) => {
        this.setData({
          modelStatus: res.data || null,
          backendOk: !!(res.data && res.data.success)
        })
      },
      fail: (err) => {
        console.error('model-status failed:', err)
        this.setData({
          modelStatus: {
            success: false,
            message: '后端未连接，请确认 FastAPI 已启动，且 apiBaseUrl 正确。'
          },
          backendOk: false
        })
      },
      complete: () => {
        this.setData({ checking: false })
      }
    })
  },

  chooseImage() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      success: (res) => {
        const file = res.tempFiles && res.tempFiles[0]
        if (!file) {
          wx.showToast({ title: '未获取到图片', icon: 'none' })
          return
        }
        this.setData({ imagePath: file.tempFilePath })
      },
      fail: (err) => {
        console.error('chooseMedia failed:', err)
        wx.showToast({ title: '选择图片失败', icon: 'none' })
      }
    })
  },

  uploadAndAnalyze() {
    const { imagePath } = this.data
    if (!imagePath) {
      wx.showToast({ title: '请先选择图片', icon: 'none' })
      return
    }

    this.setData({ loading: true, uploadProgress: 0 })

    const uploadTask = wx.uploadFile({
      url: `${app.globalData.apiBaseUrl}/api/analyze-face`,
      filePath: imagePath,
      name: 'file',
      formData: {
        scene: 'daily'
      },
      timeout: 90000,
      success: (res) => {
        try {
          const data = JSON.parse(res.data)
          if (!data.success) {
            wx.showToast({ title: data.message || '分析失败', icon: 'none' })
            return
          }
          wx.setStorageSync('lastAnalyzeResult', data)
          wx.navigateTo({ url: '/pages/result/index' })
        } catch (error) {
          console.error('parse analyze result failed:', error, res)
          wx.showToast({ title: '返回结果解析失败', icon: 'none' })
        }
      },
      fail: (err) => {
        console.error('uploadFile failed:', err)
        wx.showToast({ title: '上传失败，请检查后端连接', icon: 'none' })
      },
      complete: () => {
        this.setData({ loading: false })
      }
    })

    uploadTask.onProgressUpdate((progress) => {
      this.setData({ uploadProgress: progress.progress || 0 })
    })
  }
})
