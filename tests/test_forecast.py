import unittest
from datetime import date, timedelta
from stockpilot.forecast import forecast_product, recommendation

class ForecastTests(unittest.TestCase):
    def test_forecast_and_recommendation(self):
        history=[(date(2026,1,1)+timedelta(days=i), 10) for i in range(45)]
        forecast=forecast_product(history)
        self.assertEqual(len(forecast['predictions']),14)
        rec=recommendation(forecast, 2, lead_time=7)
        self.assertGreater(rec['suggested_order'],0)
        self.assertEqual(rec['risk'],'high')

if __name__=='__main__': unittest.main()
