const app = getApp()

Page({
  data: {
    records: []
  },

  onShow() {
    this.loadRecords()
  },

  loadRecords() {
    const key = app.globalData.historyKey
    const records = (wx.getStorageSync(key) || []).map((item) => ({
      ...item,
      titleText: item.makeupStyle || item.styleName || '妆造方案',
      summaryText: item.summary || '已生成一份妆造建议，点击查看详情。'
    }))
    this.setData({ records })
  },

  openRecord(e) {
    const id = e.currentTarget.dataset.id
    const record = this.data.records.find((item) => item.id === id)
    if (!record) {
      wx.showToast({ title: '记录不存在', icon: 'none' })
      return
    }
    wx.setStorageSync('zhisu_result', record.result)
    wx.setStorageSync('zhisu_image', record.imagePath || '')
    wx.navigateTo({ url: '/pages/result/result' })
  },

  deleteRecord(e) {
    const id = e.currentTarget.dataset.id
    const key = app.globalData.historyKey
    const next = this.data.records.filter((item) => item.id !== id)
    wx.setStorageSync(key, next)
    this.setData({ records: next })
    wx.showToast({ title: '已删除', icon: 'success' })
  },

  clearHistory() {
    wx.showModal({
      title: '确认清空',
      content: '清空后无法恢复。',
      confirmText: '清空',
      success: (res) => {
        if (res.confirm) {
          wx.setStorageSync(app.globalData.historyKey, [])
          this.setData({ records: [] })
          wx.showToast({ title: '已清空', icon: 'success' })
        }
      }
    })
  },

  goFace() {
    wx.switchTab({ url: '/pages/makeup/makeup' })
  },

  backHome() {
    wx.switchTab({ url: '/pages/index/index' })
  }
})
