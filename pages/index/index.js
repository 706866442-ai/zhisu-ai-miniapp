const { dailyCards, dateCards } = require('../../utils/mock')

Page({
  data: {
    activeTab: 'daily',
    cards: dailyCards
  },
  switchTab(e) {
    const tab = e.currentTarget.dataset.tab
    this.setData({
      activeTab: tab,
      cards: tab === 'daily' ? dailyCards : dateCards
    })
  },
  goAnalyze() {
    wx.navigateTo({ url: '/pages/analyze/index' })
  },
  goLookbook() {
    wx.navigateTo({ url: '/pages/lookbook/index' })
  },
  goScenario() {
    wx.navigateTo({ url: '/pages/scenario/index' })
  },
  goProfile() {
    wx.navigateTo({ url: '/pages/profile/index' })
  }
})
