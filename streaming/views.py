from django.contrib.auth.decorators import login_required
from django.shortcuts import render


@login_required
def live_data(request):
    return render(request, 'live_data.html', {'datasets': request.user.datasets.all()})


@login_required
def live_board(request):
    """Live board: several live charts on one canvas, fed by saved sources."""
    datasets = [{'id': d.id, 'name': d.original_filename, 'columns': d.column_names or []}
                for d in request.user.datasets.all()]
    return render(request, 'live_board.html', {'datasets_json': datasets})
