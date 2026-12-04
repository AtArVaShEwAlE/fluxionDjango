from django.urls import path

from . import group_items, sharing, views

urlpatterns = [
    path('groups', views.groups_page, name='groups'),
    path('create-group', views.create_group, name='create_group'),
    path('group/<int:group_id>', views.group_detail, name='group_detail'),
    path('update-group/<int:group_id>', views.update_group, name='update_group'),
    path('delete-group/<int:group_id>', views.delete_group, name='delete_group'),
    path('leave-group/<int:group_id>', views.leave_group, name='leave_group'),
    path('transfer-group/<int:group_id>', views.transfer_group, name='transfer_group'),
    path('group-member-role/<int:group_id>/<int:user_id>', views.member_role, name='group_member_role'),
    path('group-member-remove/<int:group_id>/<int:user_id>', views.member_remove, name='group_member_remove'),
    path('group-invite-link/<int:group_id>', views.invite_link, name='group_invite_link'),
    path('group-invite-user/<int:group_id>', views.invite_user, name='group_invite_user'),
    path('group-invite-revoke/<int:group_id>/<int:invite_id>', views.invite_revoke, name='group_invite_revoke'),
    path('group-invite-accept/<int:invite_id>', views.invite_accept, name='group_invite_accept'),
    path('group-invite-decline/<int:invite_id>', views.invite_decline, name='group_invite_decline'),
    path('join-group/<str:token>', views.join_group, name='join_group'),
    # 29B: charts shared to groups
    path('chart-group-shares/<int:chart_id>', sharing.chart_group_options, name='chart_group_options'),
    path('share-chart-group/<int:chart_id>', sharing.share_chart_group, name='share_chart_group'),
    path('unshare-chart-group/<int:chart_id>', sharing.unshare_chart_group, name='unshare_chart_group'),
    path('group-share-remove/<int:group_id>/<int:share_id>', sharing.remove_share, name='group_share_remove'),
    path('group/<int:group_id>/chart/<int:chart_id>', sharing.group_chart, name='group_chart'),
    path('group-chart-data/<int:group_id>/<int:chart_id>', sharing.group_chart_data, name='group_chart_data'),
    path('group-chart-copy/<int:group_id>/<int:chart_id>', sharing.group_chart_copy, name='group_chart_copy'),
    # 29E: reports and boards in groups
    path('item-group-shares/<str:kind>/<int:pk>', group_items.item_group_options, name='item_group_options'),
    path('share-item-group/<str:kind>/<int:pk>', group_items.share_item_group, name='share_item_group'),
    path('unshare-item-group/<str:kind>/<int:pk>', group_items.unshare_item_group, name='unshare_item_group'),
    path('group-item-remove/<int:group_id>/<str:kind>/<int:pk>', group_items.item_remove, name='group_item_remove'),
    path('group-item-save/<int:group_id>/<str:kind>', group_items.item_save, name='group_item_save'),
    path('group/<int:group_id>/build/<str:kind>', group_items.group_build, name='group_build'),
    path('group/<int:group_id>/build/<str:kind>/<int:pk>', group_items.group_build, name='group_build_edit'),
    path('group/<int:group_id>/report/<int:item_id>', group_items.group_report, name='group_report'),
    path('group/<int:group_id>/board/<int:item_id>', group_items.group_board, name='group_board'),
    path('group-report-data/<int:group_id>/<int:item_id>/<int:chart_id>', group_items.group_report_data, name='group_report_data'),
    path('group-board-data/<int:group_id>/<int:item_id>/<int:chart_id>', group_items.group_board_data, name='group_board_data'),
    path('group-board-slicers/<int:group_id>/<int:item_id>', group_items.group_board_slicers, name='group_board_slicers'),
]
