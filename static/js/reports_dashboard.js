document.addEventListener('DOMContentLoaded', function () {
  const sales = JSON.parse(document.getElementById('report-sales-data').textContent);
  const suppliers = JSON.parse(document.getElementById('supplier-credit-data').textContent);
  const salesCanvas = document.getElementById('reportSalesChart');
  const supplierCanvas = document.getElementById('supplierCreditChart');
  if (salesCanvas && window.Chart) {
    new Chart(salesCanvas, {type:'line',data:{labels:sales.labels,datasets:[{label:'Sales',data:sales.values,borderColor:'#ff8c00',backgroundColor:'rgba(255,140,0,.14)',fill:true,tension:.25,pointRadius:3,pointHoverRadius:6,pointBackgroundColor:'#ff8c00',borderWidth:2}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:item=>'UGX '+new Intl.NumberFormat('en-UG').format(item.parsed.y)}}},scales:{y:{beginAtZero:true,ticks:{callback:value=>new Intl.NumberFormat('en-UG',{notation:'compact'}).format(value)}},x:{grid:{display:false},ticks:{maxTicksLimit:12}}}}});
  }
  if (supplierCanvas && window.Chart) {
    new Chart(supplierCanvas,{type:'bar',data:{labels:suppliers.labels,datasets:[{label:'Amount owed',data:suppliers.values,backgroundColor:'#ff8c00',borderRadius:6,maxBarThickness:28}]},options:{indexAxis:'y',responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false},tooltip:{callbacks:{label:item=>'UGX '+new Intl.NumberFormat('en-UG').format(item.parsed.x)}}},scales:{x:{beginAtZero:true,ticks:{callback:value=>new Intl.NumberFormat('en-UG',{notation:'compact'}).format(value)}},y:{grid:{display:false}}}}});
  }
});
